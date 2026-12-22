/**
 * « Tous les DCE » (ADR-067): the files on their way to a notice's DCE. Each one is sent apart,
 * so the page says how much of it has gone, one refused never stops the others, and the server
 * already lists the first ones while the plans are still going. It lives outside the pages: the
 * sending goes on from one screen of the administration to the other.
 */

import { ApiError, api, apiDone, errorMessage } from "./api";
import { type Progress, goesOn, sendInParts } from "./big-upload";
import type { AdminDceContents, AdminDceUpload } from "./types";
import { pathOf } from "./upload";

export type Transfer = {
  key: string;
  notice: string;
  title: string; // of the notice
  name: string;
  size: number;
  state: "waiting" | "sending" | "checking" | "error";
  sent: number;
  cut: boolean;
  error: string | null;
  again: boolean; // stopped, not refused: « Réessayer » goes on from there
  uploadId: string | null; // on the server, once announced
};
export type Queue = {
  transfers: Transfer[];
  /** How many files have reached a DCE: the pages read it again when it moves. */
  filed: number;
  /** The uploads of the server that are over for this page (in the DCE, closed, sent again): what
   * a page read before may still name them. */
  over: ReadonlySet<string>;
};
export const NOTHING: Queue = { transfers: [], filed: 0, over: new Set() };

export type QueueDeps = {
  /** The file entirely sent; gives the upload to follow. */
  send: (
    notice: string,
    file: File,
    onProgress: (p: Progress) => void,
    signal: AbortSignal,
    onStarted: (uploadId: string) => void,
  ) => Promise<string>;
  /** What the server still checks, or refused, for a notice. */
  read: (notice: string) => Promise<AdminDceUpload[]>;
  forget: (uploadId: string) => Promise<unknown>;
  wait: (ms: number) => Promise<unknown>;
};

const PARALLEL = 2; // a small file is not stuck behind the plans
const FOLLOW_MS = 2_000;
const SHOWN_BYTES = 100_000; // « 12,3 Mo »

export function uploadQueue(deps: QueueDeps) {
  let now = NOTHING;
  let count = 0;
  let following = false;
  const listeners = new Set<() => void>();
  const jobs = new Map<string, { file: File; stop: AbortController }>();

  function set(
    transfers: Transfer[],
    filed = now.filed,
    done: (string | null)[] = [],
  ) {
    const more = done.filter((id) => id !== null);
    const over = more.length > 0 ? new Set([...now.over, ...more]) : now.over;
    now = { transfers, filed, over };
    for (const listener of listeners) listener();
  }
  const patch = (key: string, change: Partial<Transfer>) =>
    set(now.transfers.map((t) => (t.key === key ? { ...t, ...change } : t)));
  const drop = (key: string, filed = 0) =>
    set(
      now.transfers.filter((t) => t.key !== key),
      now.filed + filed,
      [now.transfers.find((t) => t.key === key)?.uploadId ?? null],
    );

  function next() {
    const sending = now.transfers.filter((t) => t.state === "sending").length;
    const free = PARALLEL - sending;
    if (free <= 0) return;
    for (const t of now.transfers
      .filter((one) => one.state === "waiting")
      .slice(0, free))
      void run(t);
  }

  async function run({ key, notice, size }: Transfer) {
    const job = jobs.get(key);
    if (!job) return;
    patch(key, { state: "sending" });
    let shown = "";
    try {
      const uploadId = await deps.send(
        notice,
        job.file,
        ({ sent, cut = false }) => {
          const step = `${Math.floor(sent / SHOWN_BYTES)} ${sent >= size} ${cut}`;
          if (step === shown) return; // nothing new to read on the screen
          shown = step;
          patch(key, { sent, cut });
        },
        job.stop.signal,
        (id) => {
          if (jobs.get(key) === job) patch(key, { uploadId: id });
          else set(now.transfers, now.filed, [id]); // given up meanwhile
        },
      );
      patch(key, { state: "checking", sent: size, cut: false, uploadId });
      void follow();
    } catch (err) {
      const again = goesOn(err);
      patch(key, {
        state: "error",
        cut: false,
        error: errorMessage(err),
        again,
      });
      if (again) return next();
    }
    jobs.delete(key);
    next();
  }

  /** What has arrived, until the server has put it in the DCE or refused it. */
  async function follow() {
    if (following) return;
    following = true;
    const checked = () => now.transfers.filter((t) => t.state === "checking");
    while (checked().length > 0) {
      await deps.wait(FOLLOW_MS);
      for (const notice of new Set(checked().map((t) => t.notice))) {
        const arrived = checked().filter((t) => t.notice === notice);
        try {
          const said = await deps.read(notice);
          for (const { key, uploadId } of arrived) {
            const upload = said.find((u) => u.id === uploadId);
            if (!upload) drop(key, 1);
            else if (upload.status === "error")
              patch(key, { state: "error", error: upload.error });
          }
        } catch (err) {
          // the session is over, the notice gone: nothing more to say here. A cut: again
          if (err instanceof ApiError && err.status >= 400 && err.status < 500)
            for (const { key } of arrived) drop(key);
        }
      }
    }
    following = false;
  }

  return {
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
    read: () => now,
    add(notice: { id: string; title: string }, files: File[]) {
      const transfers = [...now.transfers];
      const replaced: (string | null)[] = [];
      for (const file of files) {
        const name = pathOf(file);
        const same = transfers.findIndex(
          (t) => t.notice === notice.id && t.name === name,
        );
        if (same >= 0 && transfers[same].state === "error")
          replaced.push(...transfers.splice(same, 1).map((t) => t.uploadId));
        else if (same >= 0 && transfers[same].size === file.size) continue;
        const key = `${++count}`;
        jobs.set(key, { file, stop: new AbortController() });
        transfers.push({
          key,
          notice: notice.id,
          title: notice.title,
          name,
          size: file.size,
          state: "waiting",
          sent: 0,
          cut: false,
          error: null,
          again: false,
          uploadId: null,
        });
      }
      set(transfers, now.filed, replaced);
      next();
    },
    retry(key: string) {
      const found = now.transfers.find((t) => t.key === key);
      if (!found?.again) return;
      jobs.set(key, { file: jobs.get(key)!.file, stop: new AbortController() });
      patch(key, { state: "waiting", error: null, again: false });
      next();
    },
    /** « Annuler » on a file on its way, « Fermer » on a refusal. */
    dismiss(key: string) {
      const found = now.transfers.find((t) => t.key === key);
      if (!found) return;
      jobs.get(key)?.stop.abort();
      jobs.delete(key);
      drop(key);
      // on its way, the sending itself takes its parts away
      if (found.uploadId && found.state !== "sending")
        void deps.forget(found.uploadId).catch(() => undefined);
      next();
    },
    /** « Fermer » on what another page left on the server. */
    forget(uploadId: string) {
      set(now.transfers, now.filed, [uploadId]);
      void deps.forget(uploadId).catch(() => undefined);
    },
  };
}

const ROOT = "/admin/dce-library";

export const adminUploads = uploadQueue({
  send: (notice, file, onProgress, signal, onStarted) =>
    sendInParts({
      start: `${ROOT}/${notice}/uploads`,
      root: `${ROOT}/uploads`,
      files: [file],
      nameOf: pathOf,
      onProgress,
      onStarted,
      signal,
    }),
  read: async (notice) =>
    (await api<AdminDceContents>(`${ROOT}/${notice}`)).uploads,
  forget: (id) => apiDone(`${ROOT}/uploads/${id}`, { method: "DELETE" }),
  wait: (ms) => new Promise((done) => setTimeout(done, ms)),
});

/** What the server checks, refused or has halfway that the page does not already say itself. */
export function notFromHere(
  { transfers, over }: Queue,
  server: AdminDceUpload[],
): AdminDceUpload[] {
  const mine = new Set(transfers.map((t) => t.uploadId));
  const names = new Set(
    transfers.map((t) => JSON.stringify([t.notice, t.name])),
  );
  return server.filter(
    (u) =>
      !over.has(u.id) &&
      !mine.has(u.id) &&
      !(
        u.status === "receiving" &&
        names.has(JSON.stringify([u.tender_id, u.filename]))
      ),
  );
}

/** What goes on for one notice, to say it in a line while another one is open. */
export type Elsewhere = {
  id: string;
  title: string;
  sending: number;
  checking: number;
  sent: number;
  total: number;
  cut: boolean;
  refused: string[];
};

export function elsewhere(
  queue: Queue,
  server: AdminDceUpload[],
  open: string | null,
): Elsewhere[] {
  const out = new Map<string, Elsewhere>();
  const of = (id: string, title: string) => {
    const found = out.get(id) ?? {
      id,
      title,
      sending: 0,
      checking: 0,
      sent: 0,
      total: 0,
      cut: false,
      refused: [],
    };
    out.set(id, found);
    return found;
  };
  for (const t of queue.transfers) {
    if (t.notice === open) continue;
    const line = of(t.notice, t.title);
    if (t.state === "error") line.refused.push(`${t.name} : ${t.error}`);
    else if (t.state === "checking") line.checking++;
    else {
      line.sending++;
      line.sent += t.sent;
      line.total += t.size;
      line.cut ||= t.cut;
    }
  }
  for (const u of notFromHere(queue, server)) {
    if (u.tender_id === open) continue;
    const line = of(u.tender_id, u.title);
    if (u.status === "error") line.refused.push(`${u.filename} : ${u.error}`);
    else if (u.status === "checking") line.checking++;
    else line.refused.push(`${u.filename} : envoi interrompu`);
  }
  return [...out.values()];
}
