/**
 * A DCE sent in small parts (ADR-065): most DCE carry plans, and the server cuts a request that
 * is too big or too long. The files are announced (refused at once when they are too heavy), each
 * part is sent, again if it was cut, then the server checks everything by itself.
 */

import { ApiError, api } from "./api";
import { sizeLabel } from "./dce-library";

export type Progress = { sent: number; total: number };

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
export function sendingLabel({ sent, total }: Progress): string {
  return `${percent({ sent, total })} % de ${sizeLabel(total)}`;
}

export function percent({ sent, total }: Progress): number {
  return total === 0 ? 0 : Math.floor((sent / total) * 100);
}

const WAITS_MS = [1_000, 3_000, 8_000, 20_000]; // before each new try

/** A cut, or the server restarting: worth another try. A refusal is not. */
const passing = (err: unknown) =>
  err instanceof ApiError && (err.status === 0 || err.status >= 500);

async function insist<T>(
  call: () => Promise<T>,
  wait: (ms: number) => Promise<unknown>,
): Promise<T> {
  for (const ms of WAITS_MS) {
    try {
      return await call();
    } catch (err) {
      if (!passing(err)) throw err;
      await wait(ms);
    }
  }
  return call();
}

const pause = (ms: number) => new Promise((done) => setTimeout(done, ms));

export async function sendInParts({
  start,
  root,
  files,
  json = {},
  onProgress,
  wait = pause,
}: {
  /** Where the files are announced. */
  start: string;
  /** Where the parts go: ``{root}/{id}/parts/{n}``. */
  root: string;
  files: File[];
  json?: Record<string, unknown>;
  onProgress: (p: Progress) => void;
  wait?: (ms: number) => Promise<unknown>;
}): Promise<true> {
  const total = files.reduce((sum, f) => sum + f.size, 0);
  let sent = 0;
  onProgress({ sent, total });
  const { id, part_bytes } = await api<{ id: string; part_bytes: number }>(
    start,
    {
      json: {
        files: files.map((f) => ({ name: f.name, size: f.size })),
        ...json,
      },
    },
  );
  try {
    const parts = partsOf(
      files.map((f) => f.size),
      part_bytes,
    );
    for (const [n, part] of parts.entries()) {
      const raw = files[part.file].slice(part.start, part.end);
      await insist(
        () => api(`${root}/${id}/parts/${n}`, { method: "PUT", raw }),
        wait,
      );
      sent += part.end - part.start;
      onProgress({ sent, total });
    }
    await insist(() => api(`${root}/${id}/complete`, { method: "POST" }), wait);
  } catch (err) {
    // its parts take room on the server until the hourly cleaning
    await api(`${root}/${id}`, { method: "DELETE" }).catch(() => undefined);
    throw err;
  }
  return true;
}
