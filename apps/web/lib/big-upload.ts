/**
 * A DCE sent in small parts (ADR-065): most DCE carry plans, and the server cuts a request that
 * is too big or too long. The files are announced (refused at once when they are too heavy), each
 * part is sent, then the server checks everything by itself.
 *
 * A cut never loses what has gone (ADR-067): the part is sent again until the connection is back,
 * and the same files chosen again later (page closed, session over) go on where they stopped.
 */

import { API_URL, ApiError, api, failure, unreachable } from "./api";
import { sizeLabel } from "./dce-library";

export type FileProgress = { name: string; size: number; sent: number };
export type Progress = {
  sent: number;
  total: number;
  cut?: boolean; // no connection: it tries again by itself
  files?: FileProgress[];
};

/** The same cut as the server's (app/domain/uploads.py), numbered through all the files. */
export function partsOf(
  sizes: number[],
  partBytes: number,
): { file: number; start: number; end: number }[] {
  return sizes.flatMap((size, file) =>
    Array.from({ length: Math.ceil(size / partBytes) }, (_, n) => ({
      file,
      start: n * partBytes,
      end: Math.min((n + 1) * partBytes, size),
    })),
  );
}

/** « 45 % de 177 Mo » */
export function sendingLabel({ sent, total, cut }: Progress): string {
  const gone = `${percent({ sent, total })} % de ${sizeLabel(total)}`;
  return cut ? `${gone}, connexion coupée, Pilao réessaie` : gone;
}

export function percent({
  sent,
  total,
}: Pick<Progress, "sent" | "total">): number {
  return total === 0 ? 0 : Math.floor((sent / total) * 100);
}

const WAITS_MS = [1_000, 3_000, 8_000, 20_000]; // before each new try; then the last one again
const SERVER_TRIES = 12; // the server answers, but with an error: about three minutes
const SILENT_MS = 60_000; // nothing moves any more: the connection is dead, it is opened again

type Wait = (ms: number, signal?: AbortSignal) => Promise<unknown>;

/** Until the next try: at once when the connection is back, or when it is given up. */
const pause: Wait = (ms, signal) =>
  new Promise<void>((done) => {
    const end = () => {
      clearTimeout(timer);
      window.removeEventListener("online", end);
      signal?.removeEventListener("abort", end);
      done();
    };
    const timer = setTimeout(end, ms);
    window.addEventListener("online", end);
    signal?.addEventListener("abort", end);
  });

export type PutPart = (
  path: string,
  raw: Blob,
  onSent: (bytes: number) => void,
  signal?: AbortSignal,
) => Promise<void>;

/** One part, with how much of it has gone: ``fetch`` does not say it. */
const putPart: PutPart = (path, raw, onSent, signal) =>
  new Promise((ok, ko) => {
    const xhr = new XMLHttpRequest();
    let silence: ReturnType<typeof setTimeout>;
    const stop = () => xhr.abort();
    const alive = () => {
      clearTimeout(silence);
      silence = setTimeout(stop, SILENT_MS);
    };
    const over = () => {
      clearTimeout(silence);
      signal?.removeEventListener("abort", stop);
    };
    const cut = () => {
      over();
      ko(unreachable());
    };
    xhr.open("PUT", `${API_URL}${path}`);
    xhr.withCredentials = true;
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = (e) => {
      alive();
      onSent(e.loaded);
    };
    xhr.onload = () => {
      over();
      if (xhr.status >= 200 && xhr.status < 300) return ok();
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        // an answer of nginx, not of the API
      }
      ko(failure(xhr.status, body));
    };
    xhr.onerror = cut;
    xhr.onabort = cut;
    signal?.addEventListener("abort", stop);
    alive();
    xhr.send(raw);
  });

/** The bytes of a part. Read before they are sent: a file moved or changed on the computer is
 * said as such, it would look like a connection cut for ever. */
async function read(file: File, start: number, end: number): Promise<Blob> {
  try {
    return new Blob([await file.slice(start, end).arrayBuffer()]);
  } catch {
    throw new ApiError(
      400,
      "file_moved",
      `« ${file.name} » a changé de place ou de contenu sur votre ordinateur : choisissez-le à nouveau.`,
    );
  }
}

/** Stopped by the connection, the server or the end of the session, not refused: sent again, it
 * goes on from there. */
export function goesOn(err: unknown): boolean {
  return (
    err instanceof ApiError &&
    (err.status === 0 || err.status === 401 || err.status >= 500)
  );
}

/** The upload on the server, once everything has arrived: it is then checked. */
export async function sendInParts({
  start,
  root,
  files,
  json = {},
  nameOf = (f) => f.name,
  onProgress,
  onStarted,
  signal,
  put = putPart,
  wait = pause,
}: {
  /** Where the files are announced. */
  start: string;
  /** Where the parts go: ``{root}/{id}/parts/{n}``. */
  root: string;
  files: File[];
  json?: Record<string, unknown>;
  nameOf?: (file: File) => string;
  onProgress: (p: Progress) => void;
  /** Its number on the server, before the first part goes. */
  onStarted?: (id: string) => void;
  signal?: AbortSignal;
  put?: PutPart;
  wait?: Wait;
}): Promise<string> {
  const total = files.reduce((sum, f) => sum + f.size, 0);
  const gone = files.map(() => 0);
  const say = (cut: boolean, file = -1, more = 0) =>
    onProgress({
      sent: gone.reduce((sum, n) => sum + n, 0) + more,
      total,
      cut,
      files: files.map((f, i) => ({
        name: f.name,
        size: f.size,
        sent: gone[i] + (i === file ? more : 0),
      })),
    });
  /** A cut is not a refusal: again, until it goes through. */
  async function insist<T>(call: () => Promise<T>): Promise<T> {
    let errors = 0;
    for (let n = 0; ; n++) {
      try {
        signal?.throwIfAborted();
        return await call();
      } catch (err) {
        if (signal?.aborted || !(err instanceof ApiError)) throw err;
        const down =
          err.status >= 500 &&
          err.code !== "queue_unavailable" && // not kept by the server: from the start
          ++errors < SERVER_TRIES;
        if (err.status > 0 && !down) throw err;
        say(true);
        await wait(WAITS_MS[Math.min(n, WAITS_MS.length - 1)], signal);
      }
    }
  }

  say(false);
  const { id, part_bytes, received } = await insist(() =>
    api<{ id: string; part_bytes: number; received: number[] }>(start, {
      json: {
        files: files.map((f) => ({
          name: nameOf(f),
          size: f.size,
          modified: f.lastModified,
        })),
        ...json,
      },
    }),
  );
  onStarted?.(id);
  try {
    const parts = partsOf(
      files.map((f) => f.size),
      part_bytes,
    );
    const there = new Set(received);
    for (const n of there) gone[parts[n].file] += parts[n].end - parts[n].start;
    say(false);
    for (const [n, part] of parts.entries()) {
      if (there.has(n)) continue;
      const raw = await read(files[part.file], part.start, part.end);
      await insist(() =>
        put(
          `${root}/${id}/parts/${n}`,
          raw,
          (bytes) => say(false, part.file, Math.min(bytes, raw.size)),
          signal,
        ),
      );
      gone[part.file] += part.end - part.start;
      say(false);
    }
    let lost = false;
    await insist(async () => {
      try {
        await api(`${root}/${id}/complete`, { method: "POST" });
      } catch (err) {
        const status = err instanceof ApiError ? err.status : null;
        if (status === 404 && lost) return; // taken the first time, and already checked
        lost ||= status !== null && (status === 0 || status >= 500);
        throw err;
      }
    });
  } catch (err) {
    // given up or refused: its parts go. The connection, the server or the session over: they
    // stay, the same files chosen again go on from there.
    if (!goesOn(err) || signal?.aborted)
      await api(`${root}/${id}`, { method: "DELETE" }).catch(() => undefined);
    throw err;
  }
  return id;
}
