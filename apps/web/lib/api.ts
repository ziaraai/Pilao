/**
 * Client for the Pilao API. The browser calls the API directly with the session cookie
 * (httpOnly, SameSite=Lax): the API must live on the same site (e.g. api.pilao.fr next to
 * app.pilao.fr) and allow this origin (CORS). See docs/12-decisions.md, ADR-017.
 */

export const API_URL = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"
).replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    /** A 422: the message of each refused field, to show under it. */
    public fields: Record<string, string> = {},
  ) {
    super(message);
  }
}

type FastApiDetail = { loc?: (string | number)[]; msg?: string }[];

/** French message for a FastAPI/Pydantic validation error (422). */
export function validationMessage(detail: unknown): string {
  if (!Array.isArray(detail) || detail.length === 0)
    return "Certaines informations sont invalides.";
  const parts = (detail as FastApiDetail).map((d) => {
    const msg = d.msg ?? "";
    // Our own validators already speak French: keep their message as written.
    if (msg.startsWith("Value error, "))
      return msg.slice("Value error, ".length);
    const field = d.loc?.filter((x) => x !== "body").join(".") ?? "";
    return translate(msg, field);
  });
  return [...new Set(parts)].join(" ");
}

/** Each refused field of a 422 and its French message, without the field's name (it is
 * shown under the field). */
export function validationFields(detail: unknown): Record<string, string> {
  if (!Array.isArray(detail)) return {};
  const out: Record<string, string> = {};
  for (const d of detail as FastApiDetail) {
    const key = d.loc?.filter((x) => x !== "body").pop();
    if (key === undefined || String(key) in out) continue;
    const msg = d.msg ?? "";
    const text = msg.startsWith("Value error, ")
      ? msg.slice("Value error, ".length)
      : translate(msg, "")
          .replace(/^Champ : /, "")
          .replace(/^ : /, "");
    out[String(key)] = text.charAt(0).toUpperCase() + text.slice(1);
  }
  return out;
}

function translate(msg: string, field: string): string {
  const label = FIELD_LABELS[field.split(".").pop() ?? ""] ?? field;
  const atLeast = msg.match(/at least (\d+) character/);
  if (atLeast) return `${label} : ${atLeast[1]} caractères minimum.`;
  const atMost = msg.match(/at most (\d+) character/);
  if (atMost) return `${label} : ${atMost[1]} caractères maximum.`;
  if (/valid email/i.test(msg)) return "Adresse e-mail invalide.";
  if (/Field required/.test(msg)) return `${label} : champ obligatoire.`;
  if (/greater than or equal/.test(msg))
    return `${label} : valeur trop petite.`;
  if (/less than or equal/.test(msg)) return `${label} : valeur trop grande.`;
  return `${label || "Champ"} : valeur invalide.`; // other Pydantic messages are English
}

const FIELD_LABELS: Record<string, string> = {
  email: "E-mail",
  password: "Mot de passe",
  full_name: "Nom",
  siret: "SIRET",
  org_name: "Raison sociale",
  title: "Intitulé",
  name: "Nom",
  qualification: "Qualification",
  count: "Nombre",
  quantity: "Quantité",
  client_name: "Client",
  departments: "Départements",
  cpv_codes: "Codes CPV",
  valid_until: "Date de fin",
  kind: "Type",
};

type Options = {
  method?: string;
  json?: unknown;
  form?: FormData;
  body?: Blob; // sent as it is, under its own type
  signal?: AbortSignal;
  keepalive?: boolean; // sent even while the page is being left
};

/** The company was suspended while a page was open: back to the sign-in page, which says so.
 * Not from the sign-in pages themselves, which show the message where it was asked. */
function leaveSuspendedSpace(): void {
  if (typeof window === "undefined") return;
  const here = window.location.pathname;
  const signIn = [
    "/connexion",
    "/invitation",
    "/verifier-email",
    "/nouveau-mot-de-passe",
  ];
  if (signIn.some((p) => here.startsWith(p))) return;
  // Full reload on purpose: nothing of the suspended space may stay in memory.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.assign("/connexion?suspendu=1");
}

/** A module was turned off while one of its pages was open: reload, and the page then shows
 * the card « Ce module n'est pas activé » (lot 3). At most once in 30 seconds, so that a page
 * still asking after the reload never loops. */
function reloadForModules(): void {
  if (typeof window === "undefined") return;
  const key = "pilao_module_reload";
  try {
    const last = Number(window.sessionStorage.getItem(key) ?? 0);
    if (Date.now() - last < 30_000) return;
    window.sessionStorage.setItem(key, String(Date.now()));
  } catch {
    return; // no storage: no way to tell a loop from a first time, stay on the page
  }
  window.location.reload();
}

type Answer = { status: number; ok: boolean; text: string };

type Reading = {
  answer: Promise<Answer>;
  began: number;
  readers: number;
  stop: AbortController;
};

/** The readings under way, by address: several parts of a page that open together and ask for
 * the same thing wait for the same answer. Forgotten as soon as something is written, then once
 * more when it is done: what was read before is out of date. */
const underWay = new Map<string, Reading>();
const TOGETHER = 250; // ms: a page opening, not a page that asks again

export const forgetReadings = () => underWay.clear();

const methodOf = ({ method, json, form, body }: Options) =>
  method ?? (json || form || body ? "POST" : "GET");

async function call(path: string, options: Options): Promise<Response> {
  const { json, form, body, signal, keepalive } = options;
  const method = methodOf(options);
  const writes = method !== "GET";
  if (writes) forgetReadings();
  try {
    return await fetch(`${API_URL}${path}`, {
      method,
      credentials: "include",
      headers:
        json !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: json !== undefined ? JSON.stringify(json) : (form ?? body),
      signal,
      keepalive,
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw unreachable();
  } finally {
    if (writes) forgetReadings();
  }
}

async function answered(path: string, options: Options): Promise<Answer> {
  const res = await call(path, options);
  const { status, ok } = res;
  return { status, ok, text: status === 204 ? "" : await read(res) };
}

function begin(path: string): Reading {
  const stop = new AbortController();
  const answer = answered(path, { signal: stop.signal });
  const reading = { answer, began: Date.now(), readers: 0, stop };
  const over = () => {
    if (underWay.get(path) === reading) underWay.delete(path);
  };
  answer.then(over, over);
  underWay.set(path, reading);
  return reading;
}

/** The answer of a reading shared with the other parts of the page. One that leaves (``signal``)
 * stops waiting; the last one to leave stops the reading. */
function readTogether(path: string, signal?: AbortSignal): Promise<Answer> {
  if (signal?.aborted) return Promise.reject(left());
  const last = underWay.get(path);
  const reading =
    last && Date.now() - last.began < TOGETHER ? last : begin(path);
  reading.readers += 1;
  if (!signal) return reading.answer;
  return new Promise((resolve, reject) => {
    const leave = () => {
      reject(left());
      reading.readers -= 1;
      if (reading.readers > 0) return;
      if (underWay.get(path) === reading) underWay.delete(path);
      reading.stop.abort();
    };
    signal.addEventListener("abort", leave, { once: true });
    const done = () => signal.removeEventListener("abort", leave);
    reading.answer.finally(done).then(resolve, reject);
  });
}

const left = () => new DOMException("La page a été quittée.", "AbortError");

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  // on a server, which answers several people, nothing is ever shared
  const together = typeof window !== "undefined" && methodOf(options) === "GET";
  const res = await (together
    ? readTogether(path, options.signal)
    : answered(path, options));
  if (res.status === 204) return undefined as T;
  const { text } = res;
  let data: unknown = null;
  try {
    if (text) data = JSON.parse(text);
  } catch {
    throw failure(res.status, null); // a page of the server in front, not the API
  }
  if (!res.ok) throw failure(res.status, data);
  return data as T;
}

/** The body as text. Asked again meanwhile (aborted) or cut on the way: thrown, never taken
 * for an empty answer. */
async function read(res: Response): Promise<string> {
  try {
    return await res.text();
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    if (res.ok) throw unreachable();
    return "";
  }
}

/** For an answer that is a file or a sound, not JSON. */
export async function apiBlob(
  path: string,
  options: Options = {},
): Promise<Blob> {
  const res = await call(path, options);
  if (!res.ok) throw failure(res.status, await res.json().catch(() => null));
  try {
    return await res.blob();
  } catch {
    throw unreachable(); // cut on the way
  }
}

/** A refusal of the API, from its status and its body. */
export function failure(status: number, data: unknown): ApiError {
  const body = data as {
    error?: { code: string; message: string };
    detail?: unknown;
  } | null;
  if (body?.error?.code === "account_suspended") leaveSuspendedSpace();
  if (body?.error?.code === "module_disabled") reloadForModules();
  if (body?.error)
    return new ApiError(status, body.error.code, body.error.message);
  if (status === 422)
    return new ApiError(
      422,
      "validation",
      validationMessage(body?.detail),
      validationFields(body?.detail),
    );
  if (status === 413)
    return new ApiError(
      413,
      "too_large",
      "Envoi trop volumineux pour le serveur.",
    );
  return new ApiError(
    status,
    "unexpected",
    `Erreur inattendue (${status}). Réessayez plus tard.`,
  );
}

/** The connection cut before any answer. */
export function unreachable(): ApiError {
  return new ApiError(
    0,
    "network",
    "Le service est injoignable. Vérifiez votre connexion et réessayez.",
  );
}

/** For a call whose answer has no body (204, e.g. a DELETE): `true` once it is done, so that
 * `useAction().run` can tell it from a failure (which gives `undefined`). */
export async function apiDone(
  path: string,
  options: Options = {},
): Promise<true> {
  await api<unknown>(path, options);
  return true;
}

export function errorMessage(err: unknown): string {
  return err instanceof ApiError
    ? err.message
    : "Une erreur inattendue s'est produite.";
}
