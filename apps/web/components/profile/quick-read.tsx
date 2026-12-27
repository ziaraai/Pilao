"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { ItemForm } from "@/components/profile/item-form";
import { Alert, Button, Spinner } from "@/components/ui";
import { UploadButton } from "@/components/upload";
import { api, apiDone, ApiError } from "@/lib/api";
import { useAction, useApi, useLeaveWarning } from "@/lib/hooks";
import { isPhoto, lightPhoto } from "@/lib/photos";
import {
  notesFor,
  READ_ACCEPT,
  READS,
  readsIn,
  startOf,
  stateText,
} from "@/lib/quick-read";
import type { ProfileRead, ReadKind } from "@/lib/types";

const reading = (r: ProfileRead) => r.status === "reading";

/** Sends the files, one reading for each machine or product. */
export function useReadings(kind: ReadKind) {
  const [progress, setProgress] = useState<string | null>(null);
  const action = useAction();
  useLeaveWarning(action.busy);

  async function send(files: File[]): Promise<ProfileRead[] | undefined> {
    const groups = readsIn(kind, files);
    const made = await action.run(async () => {
      const out: ProfileRead[] = [];
      for (const [i, group] of groups.entries()) {
        setProgress(
          groups.length > 1
            ? `Envoi du fichier ${i + 1} sur ${groups.length}…`
            : "Envoi du fichier…",
        );
        const form = new FormData();
        form.append("kind", kind);
        for (const file of group)
          form.append("files", isPhoto(file) ? await lightPhoto(file) : file);
        out.push(await api<ProfileRead>("/profile/reads", { form }));
      }
      return out;
    });
    setProgress(null);
    return made;
  }
  return { send, progress, busy: action.busy, error: action.error };
}

/**
 * « Remplir sans taper » (US-1.9, ADR-101): the photo of a plate, a safety sheet, a CV. Pilao
 * reads each one; the usual form opens filled, what is to be checked in yellow. Nothing goes in
 * the profile before « Enregistrer »; what is left stays here for a week.
 */
export function QuickRead({
  kind,
  open,
  onClose,
  onSaved,
}: {
  kind: ReadKind;
  /** The drop zone is shown; what waits is always shown. */
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const what = READS[kind];
  const mine = (r: ProfileRead) => r.kind === kind;
  const list = useApi<ProfileRead[]>("/profile/reads", (items) =>
    items.some((r) => mine(r) && reading(r)),
  );
  // undefined: the first one ready opens by itself, for the files sent just now
  const [shown, setShown] = useState<string | null | undefined>(null);
  const { send, progress, busy, error } = useReadings(kind);
  const act = useAction();
  const items = (list.data ?? []).filter(mine);
  const current =
    shown === undefined
      ? items.find((r) => r.status === "ready")?.id
      : (shown ?? undefined);

  async function on(id: string, how: "read" | "drop") {
    const done = await act.run(() =>
      how === "read"
        ? apiDone(`/profile/reads/${id}/read`, { method: "POST" })
        : apiDone(`/profile/reads/${id}`, { method: "DELETE" }),
    );
    if (!done) return;
    setShown(undefined);
    list.reload();
  }

  return (
    <>
      {items.length > 0 && (
        <section
          aria-label={`À vérifier : ${what.title}`}
          className="rounded-md ring-1 ring-amber-300"
        >
          <h3 className="rounded-t-md bg-amber-50 px-4 py-2 text-sm font-bold text-amber-950">
            À vérifier ({items.length})
          </h3>
          <ul className="divide-y divide-slate-200">
            {items.map((r) => (
              <li key={r.id} className="space-y-3 px-4 py-3">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <p
                    role={reading(r) ? "status" : undefined}
                    className={`flex min-w-0 flex-1 basis-60 items-center gap-2 text-sm break-words ${r.status === "error" ? "text-red-800" : "font-semibold text-slate-900"}`}
                  >
                    {reading(r) && <Spinner />}
                    {stateText(r)}
                  </p>
                  {r.status === "ready" && current !== r.id && (
                    <Button
                      variant="secondary"
                      aria-label={`Vérifier ${stateText(r)}`}
                      onClick={() => setShown(r.id)}
                    >
                      Vérifier
                    </Button>
                  )}
                  {r.status === "error" && (
                    <Button
                      variant="secondary"
                      busy={act.busy}
                      aria-label={`Relire ${r.filename}`}
                      onClick={() => void on(r.id, "read")}
                    >
                      Relire
                    </Button>
                  )}
                  {!reading(r) && (
                    <Button
                      variant="ghost"
                      disabled={act.busy}
                      aria-label={`Ne pas garder ${stateText(r)}`}
                      onClick={() => void on(r.id, "drop")}
                    >
                      Ne pas garder
                    </Button>
                  )}
                </div>
                {r.status === "ready" && current === r.id && (
                  <CheckForm
                    read={r}
                    onLater={() => setShown(null)}
                    onSaved={() => {
                      setShown(undefined); // the next one
                      list.reload();
                      onSaved();
                    }}
                  />
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      {act.error && <Alert tone="danger">{act.error}</Alert>}
      {open && (
        <div className="space-y-3">
          <UploadButton
            id={`read-${kind}`}
            label="Lire le CV"
            accept={READ_ACCEPT}
            multiple
            camera
            immediate={kind !== "person"} // the pages of a CV go together
            busy={busy}
            title={what.title}
            hint={what.hint}
            pickLabel="Choisir le fichier"
            compact
            onFiles={async (files) => {
              setShown(undefined);
              await send(files);
              list.reload();
            }}
          />
          {progress && (
            <p role="status" className="text-sm text-slate-700">
              {progress}
            </p>
          )}
          {error && <Alert tone="danger">{error}</Alert>}
          <Button variant="ghost" onClick={onClose}>
            Fermer
          </Button>
        </div>
      )}
    </>
  );
}

const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));

/** The same reading inside a form already open (an article of the stock): one file, and what it
 * says comes back to the form. */
export function ReadIntoForm({
  kind,
  onRead,
}: {
  kind: "equipment" | "product";
  onRead: (read: ProfileRead) => void;
}) {
  const what = READS[kind];
  const [open, setOpen] = useState(false);
  const { send, progress, busy, error } = useReadings(kind);
  const follow = useAction();
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);

  async function give(files: File[]) {
    const made = await send(files.slice(0, 1));
    if (!made) return;
    const read = await follow.run(async () => {
      let now = made[0];
      while (reading(now) && here.current) {
        await wait(1500);
        now = await api<ProfileRead>(`/profile/reads/${now.id}`);
      }
      if (now.status === "error") {
        await apiDone(`/profile/reads/${now.id}`, { method: "DELETE" });
        throw new ApiError(
          0,
          "unread",
          now.error ?? "Ce fichier n'a pas pu être lu.",
        );
      }
      return now;
    });
    if (!read || !here.current) return;
    setOpen(false);
    onRead(read);
  }

  if (!open)
    return (
      <Button type="button" variant="secondary" onClick={() => setOpen(true)}>
        {what.button}
      </Button>
    );
  return (
    <div className="space-y-2">
      <UploadButton
        id={`article-read-${kind}`}
        label="Lire"
        accept={READ_ACCEPT}
        camera
        immediate
        compact
        busy={busy || follow.busy}
        title={what.title}
        hint="Pilao remplit les cases vides, vous vérifiez."
        pickLabel="Choisir le fichier"
        onFiles={(files) => void give(files)}
      />
      {(progress || follow.busy) && (
        <p
          role="status"
          className="flex items-center gap-2 text-sm text-slate-700"
        >
          <Spinner />
          {progress ?? "Lecture en cours…"}
        </p>
      )}
      {(error || follow.error) && (
        <Alert tone="danger">{error ?? follow.error}</Alert>
      )}
    </div>
  );
}

/** What was read, in the usual form: a new line, or the one the profile already has. */
function CheckForm({
  read,
  onSaved,
  onLater,
}: {
  read: ProfileRead;
  onSaved: () => void;
  onLater: () => void;
}) {
  const what = READS[read.kind];
  const [completing, setCompleting] = useState(read.same !== null);
  const notes = notesFor(read, completing);
  const same = read.same;
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-700">
        Lu dans{" "}
        <Link
          href={`/fichier/${read.file_id}`}
          target="_blank"
          className="font-semibold text-sky-800 underline"
        >
          {read.filename}
        </Link>
        . Corrigez si besoin, puis enregistrez.
      </p>
      {notes.file && <Alert tone="warning">{notes.file}</Alert>}
      {same && (
        <fieldset className="space-y-1 rounded-md bg-sky-50 p-3 text-sm ring-1 ring-inset ring-sky-200">
          <legend className="sr-only">Déjà enregistré</legend>
          <label className="flex items-start gap-2">
            <input
              type="radio"
              name={`same-${read.id}`}
              className="mt-0.5"
              checked={completing}
              onChange={() => setCompleting(true)}
            />
            <span>
              « {same.name} » est déjà dans votre{" "}
              {same.in_stock ? "stock" : "profil"} : compléter sa ligne
            </span>
          </label>
          <label className="flex items-start gap-2">
            <input
              type="radio"
              name={`same-${read.id}`}
              className="mt-0.5"
              checked={!completing}
              onChange={() => setCompleting(false)}
            />
            {what.another}
          </label>
        </fieldset>
      )}
      <ItemForm
        key={String(completing)}
        path={`read-${read.id}`}
        columns={what.columns}
        start={startOf(read, completing)}
        notes={notes}
        send={(line) =>
          api(`/profile/reads/${read.id}/save`, {
            json: { line, into: completing ? same?.id : null },
          })
        }
        submitLabel="Enregistrer"
        onSaved={onSaved}
        onCancel={onLater}
        cancelLabel="Plus tard"
      />
    </div>
  );
}
