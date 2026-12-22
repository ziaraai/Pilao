"use client";

import Link from "next/link";
import { type ReactNode, useEffect, useRef, useSyncExternalStore } from "react";

import { SendingBar } from "@/components/sending";
import { Alert, Button, Loading, Spinner } from "@/components/ui";
import { UploadButton } from "@/components/upload";
import { useAdminAction, useAdminApi } from "@/lib/admin-auth";
import { api, apiDone } from "@/lib/api";
import { percent, sendingLabel } from "@/lib/big-upload";
import {
  type FileGroup,
  fileSize,
  folderOf,
  groupFiles,
  nameOf,
  notSeen,
  sizeLabel,
} from "@/lib/dce-library";
import { formatDateTimeShort } from "@/lib/format";
import type {
  AdminDceContents,
  AdminDceFile,
  AdminDceNotice,
  AdminDceUpload,
} from "@/lib/types";
import {
  NOTHING,
  type Transfer,
  adminUploads,
  elsewhere,
} from "@/lib/upload-queue";

const ROOT = "/admin/dce-library";
const CHECK_MS = 4_000; // files sent from another page, being checked
const MANY = 12; // a type with more files is folded (the plans)
const SMALL = "px-2.5 py-1 text-xs";

/** The files on their way, whatever the screen of the administration. */
export function useUploads() {
  return useSyncExternalStore(
    adminUploads.subscribe,
    adminUploads.read,
    () => NOTHING,
  );
}

const files = (n: number) => `${n} fichier${n > 1 ? "s" : ""}`;

/**
 * The DCE of one notice, file by file (ADR-067): drop the files, see each one go, see what has
 * arrived by type, add, remove; then « DCE complet » gives it to the companies.
 */
export function NoticeDce({
  notice,
  children,
  onChanged,
  onFinished,
  onRemoved,
}: {
  notice: Pick<AdminDceNotice, "id" | "title" | "guide">;
  /** What the notice is, next to the drop zone. */
  children: ReactNode;
  /** The files changed: counts and lists around are to be read again. */
  onChanged: () => void;
  onFinished?: (files: number) => void;
  onRemoved?: () => void;
}) {
  const dce = useAdminApi<AdminDceContents>(`${ROOT}/${notice.id}`);
  const { transfers, filed } = useUploads();
  const act = useAdminAction();
  const { reload } = dce;

  const changed = useRef(onChanged);
  useEffect(() => {
    changed.current = onChanged;
  }, [onChanged]);
  const seen = useRef(filed);
  useEffect(() => {
    if (seen.current === filed) return;
    seen.current = filed;
    reload();
    changed.current();
  }, [filed, reload]);

  const mine = transfers.filter((t) => t.notice === notice.id);
  const known = new Set(transfers.map((t) => t.uploadId));
  const others = (dce.data?.uploads ?? []).filter(
    (u) =>
      !known.has(u.id) &&
      !(u.status === "receiving" && mine.some((t) => t.name === u.filename)),
  );
  const checking = others.filter((u) => u.status === "checking").length;
  useEffect(() => {
    if (checking === 0) return;
    const timer = setInterval(() => {
      reload();
      changed.current();
    }, CHECK_MS);
    return () => clearInterval(timer);
  }, [checking, reload]);

  async function change(fn: () => Promise<unknown>): Promise<boolean> {
    const done = await act.run(async () => {
      await fn();
      return true;
    });
    if (done) {
      reload();
      changed.current();
    }
    return done === true;
  }
  const open = (path: string) =>
    void act.run(async () => {
      const { url } = await api<{ url: string }>(path);
      window.location.assign(url);
    });

  const d = dce.data;
  const there = d?.files.filter((f) => f.received).length ?? 0;
  const onTheWay =
    mine.filter((t) => t.state !== "error").length +
    others.filter((u) => u.status === "checking").length;

  async function finish() {
    if (
      await change(() =>
        apiDone(`${ROOT}/${notice.id}/finish`, { method: "POST" }),
      )
    )
      onFinished?.(there);
  }
  async function remove() {
    if (
      !window.confirm(
        `Effacer tous les fichiers de ce DCE ? L'annonce revient dans la liste.${d?.status === "done" ? " Ils restent dans les dossiers clients où ils sont déjà." : ""}`,
      )
    )
      return;
    for (const t of mine) adminUploads.dismiss(t.key);
    if (
      await change(() => apiDone(`${ROOT}/${notice.id}`, { method: "DELETE" }))
    )
      onRemoved?.();
  }

  return (
    <>
      <div className="grid gap-5 p-5 lg:grid-cols-2">
        <div className="min-w-0 space-y-3">{children}</div>
        <div className="min-w-0 space-y-3">
          {d?.status !== "done" && notice.guide.length > 0 && (
            <ol className="space-y-1 text-sm text-slate-700">
              {notice.guide.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ol>
          )}
          <UploadButton
            key={notice.id}
            id="dce-file"
            label="Enregistrer"
            multiple
            immediate
            compact
            title={
              there > 0
                ? "Glissez ici les fichiers à ajouter"
                : "Glissez ici tous les fichiers du DCE"
            }
            hint="ZIP, PDF, Word, Excel, plans… en une ou plusieurs fois, jusqu'à 1 Go. Les ZIP sont ouverts."
            onFiles={(chosen) => {
              adminUploads.add(notice, chosen);
              onChanged(); // this notice stays the one open
            }}
          />
          <Transfers mine={mine} others={others} onForgotten={reload} />
        </div>
      </div>
      <div className="space-y-4 border-t border-slate-200 p-5">
        {act.error && <Alert tone="danger">{act.error}</Alert>}
        {dce.error && !d && <Alert tone="danger">{dce.error}</Alert>}
        {!d && !dce.error && <Loading />}
        {d && d.files.length === 0 && (
          <p className="text-sm text-slate-600">
            {onTheWay > 0
              ? "Les fichiers apparaîtront ici, rangés par type, dès leur arrivée."
              : "Aucun fichier dans ce DCE pour le moment."}
          </p>
        )}
        {d && d.files.length > 0 && (
          <>
            <Summary d={d} />
            <div className="space-y-2">
              {groupFiles(d.files).map((g) => (
                <Group
                  key={g.kind}
                  group={g}
                  busy={act.busy}
                  onOpen={(f) =>
                    open(`${ROOT}/${notice.id}/files/${f.id}/download-url`)
                  }
                  onRemove={(f) => {
                    if (
                      window.confirm(
                        `Supprimer « ${nameOf(f.path)} » de ce DCE ?${d.status === "done" ? " Il reste dans les dossiers clients où il est déjà." : ""}`,
                      )
                    )
                      void change(() =>
                        apiDone(`${ROOT}/${notice.id}/files/${f.id}`, {
                          method: "DELETE",
                        }),
                      );
                  }}
                />
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {d.status === "draft" && (
                <Button
                  type="button"
                  disabled={act.busy || onTheWay > 0 || there === 0}
                  onClick={() => void finish()}
                >
                  DCE complet : mettre à disposition
                </Button>
              )}
              {there > 0 && (
                <Button
                  type="button"
                  variant="secondary"
                  disabled={act.busy}
                  onClick={() => open(`${ROOT}/${notice.id}/download-url`)}
                >
                  Tout télécharger
                </Button>
              )}
              <Button
                type="button"
                variant="ghost"
                disabled={act.busy}
                onClick={() => void remove()}
              >
                Tout effacer
              </Button>
              {d.status === "draft" && onTheWay > 0 && (
                <span className="text-sm text-slate-600">
                  Attendez que tout soit arrivé et vérifié.
                </span>
              )}
            </div>
          </>
        )}
      </div>
    </>
  );
}

/** How many files, whether the companies have them, what was not recognised. */
function Summary({ d }: { d: AdminDceContents }) {
  const there = d.files.filter((f) => f.received);
  const missing = notSeen(d.files);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h4 className="text-sm font-bold text-brand-navy">
          Fichiers du DCE : {files(there.length)},{" "}
          {sizeLabel(there.reduce((sum, f) => sum + f.size_bytes, 0))}
        </h4>
        <p
          className={`text-sm font-semibold ${d.status === "done" ? "text-emerald-800" : "text-amber-800"}`}
        >
          {d.status === "done"
            ? `Disponible pour vos clients (${formatDateTimeShort(d.notice.fetched_at)})`
            : "Pas encore disponible pour vos clients"}
        </p>
      </div>
      {missing.length > 0 && (
        <p className="text-sm text-amber-900">
          Pas reconnu : {missing.join(", ")}. Vérifiez qu&apos;il ne manque
          rien.
        </p>
      )}
    </div>
  );
}

function Group({
  group,
  busy,
  onOpen,
  onRemove,
}: {
  group: FileGroup;
  busy: boolean;
  onOpen: (f: AdminDceFile) => void;
  onRemove: (f: AdminDceFile) => void;
}) {
  return (
    <details
      open={group.files.length <= MANY}
      className="overflow-hidden rounded-md border border-slate-300"
    >
      <summary className="cursor-pointer bg-slate-100 px-3 py-2 text-sm font-semibold text-slate-800">
        {group.label} ({group.files.length})
      </summary>
      <ul className="divide-y divide-slate-200">
        {group.files.map((f) => (
          <li
            key={f.id}
            className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-3 py-2 text-sm"
          >
            <span className="min-w-0 flex-1 basis-56">
              <span className="font-medium break-words">{nameOf(f.path)}</span>
              {folderOf(f.path) && (
                <span className="block text-xs break-words text-slate-500">
                  {folderOf(f.path)}
                </span>
              )}
              {f.note && (
                <span className="block text-xs text-amber-900">{f.note}</span>
              )}
            </span>
            <span className="flex items-center gap-1.5 whitespace-nowrap">
              <span className="mr-1 text-slate-600 tabular-nums">
                {f.received ? fileSize(f.size_bytes) : "Pas reçu"}
              </span>
              {f.received && (
                <Button
                  type="button"
                  variant="secondary"
                  className={SMALL}
                  disabled={busy}
                  aria-label={`Télécharger ${nameOf(f.path)}`}
                  onClick={() => onOpen(f)}
                >
                  Télécharger
                </Button>
              )}
              <Button
                type="button"
                variant="ghost"
                className={SMALL}
                disabled={busy}
                aria-label={`Supprimer ${nameOf(f.path)}`}
                onClick={() => onRemove(f)}
              >
                Supprimer
              </Button>
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Each file on its way: how much has gone, then checked; or why it was refused. */
function Transfers({
  mine,
  others,
  onForgotten,
}: {
  mine: Transfer[];
  others: AdminDceUpload[];
  onForgotten: () => void;
}) {
  if (mine.length + others.length === 0) return null;
  const going = mine.filter(
    (t) => t.state === "waiting" || t.state === "sending",
  );
  const sum = {
    sent: going.reduce((n, t) => n + t.sent, 0),
    total: going.reduce((n, t) => n + t.size, 0),
  };
  const forget = async (u: AdminDceUpload) => {
    await apiDone(`${ROOT}/uploads/${u.id}`, { method: "DELETE" }).catch(
      () => undefined,
    );
    onForgotten();
  };
  return (
    <section
      aria-label="Fichiers en cours d'envoi"
      className="overflow-hidden rounded-md text-sm ring-1 ring-inset ring-slate-300"
    >
      {going.length > 0 && (
        <p className="bg-blue-50 px-3 py-2 font-semibold text-blue-900">
          <span role="status">Envoi de {files(going.length)}</span>
          <span aria-hidden> : {sendingLabel(sum)}</span>
          <span className="block text-xs font-normal">
            Gardez cette fenêtre ouverte. Vous pouvez passer à une autre
            annonce.
          </span>
        </p>
      )}
      <ul className="max-h-96 divide-y divide-slate-200 overflow-y-auto">
        {mine.map((t) => (
          <li key={t.key} className="space-y-1 px-3 py-2">
            <Line
              name={t.name}
              size={t.size}
              onRetry={t.again ? () => adminUploads.retry(t.key) : undefined}
              action={t.state === "error" ? "Fermer" : "Annuler"}
              onAction={
                t.state === "checking"
                  ? undefined
                  : () => adminUploads.dismiss(t.key)
              }
            />
            {t.state === "sending" && (
              <SendingBar
                progress={{ sent: t.sent, total: t.size, cut: t.cut }}
                label={`Envoi de ${t.name}`}
              />
            )}
            <State
              state={t.state}
              error={t.error}
              text={
                t.state === "waiting"
                  ? "En attente"
                  : t.cut
                    ? "Connexion coupée : l'envoi reprendra tout seul"
                    : `Envoyé : ${sizeLabel(t.sent)} sur ${sizeLabel(t.size)} (${percent({ sent: t.sent, total: t.size })} %)`
              }
            />
          </li>
        ))}
        {others.map((u) => (
          <li key={u.id} className="space-y-1 px-3 py-2">
            <Line
              name={u.filename}
              size={u.size_bytes}
              action="Fermer"
              onAction={
                u.status === "checking" ? undefined : () => void forget(u)
              }
            />
            <State
              state={u.status === "receiving" ? "error" : u.status}
              error={
                u.status === "receiving"
                  ? `Envoi interrompu à ${sendingLabel({ sent: u.sent_bytes, total: u.size_bytes })}. Redéposez ce fichier : il reprendra où il s'est arrêté.`
                  : u.error
              }
            />
          </li>
        ))}
      </ul>
    </section>
  );
}

function Line({
  name,
  size,
  onRetry,
  action,
  onAction,
}: {
  name: string;
  size: number;
  onRetry?: () => void;
  action: string;
  onAction?: () => void;
}) {
  return (
    <p className="flex items-baseline justify-between gap-3">
      <span className="min-w-0 font-medium break-words">{name}</span>
      <span className="flex shrink-0 items-baseline gap-3 text-xs text-slate-600">
        <span className="tabular-nums">{fileSize(size)}</span>
        {onRetry && (
          <button
            type="button"
            className="font-semibold text-brand-navy underline"
            aria-label={`Réessayer : ${name}`}
            onClick={onRetry}
          >
            Réessayer
          </button>
        )}
        {onAction && (
          <button
            type="button"
            className="font-semibold text-brand-navy underline"
            aria-label={`${action} : ${name}`}
            onClick={onAction}
          >
            {action}
          </button>
        )}
      </span>
    </p>
  );
}

function State({
  state,
  error,
  text,
}: {
  state: Transfer["state"];
  error: string | null;
  text?: string;
}) {
  if (state === "error")
    return (
      <p role="alert" className="text-xs text-red-700">
        {error}
      </p>
    );
  if (state === "checking")
    return (
      <p className="flex items-center gap-1.5 text-xs text-emerald-800">
        <Spinner /> Arrivé, vérification en cours
      </p>
    );
  return <p className="text-xs text-slate-600">{text}</p>;
}

/** The other notices whose files are on their way, in a line each. */
export function UploadsElsewhere({
  server,
  open,
}: {
  server: AdminDceUpload[];
  open: string | null;
}) {
  const { transfers } = useUploads();
  const lines = elsewhere(transfers, server, open);
  if (lines.length === 0) return null;
  return (
    <ul aria-label="Envois des autres annonces" className="space-y-2">
      {lines.map((l) => (
        <li
          key={l.id}
          className={`space-y-1.5 rounded-md px-3 py-2 text-sm ring-1 ring-inset ${l.refused.length > 0 ? "bg-red-50 text-red-900 ring-red-200" : "bg-blue-50 text-blue-900 ring-blue-200"}`}
        >
          <p className="flex flex-wrap items-baseline justify-between gap-x-4">
            <span className="min-w-0 break-words">
              <strong>{l.title}</strong> :{" "}
              {[
                l.sending > 0 &&
                  `envoi de ${files(l.sending)}, ${sendingLabel(l)}`,
                l.checking > 0 && `vérification de ${files(l.checking)}`,
                ...l.refused,
              ]
                .filter(Boolean)
                .join(" ; ")}
            </span>
            <Link
              className="font-semibold underline"
              href={`/admin/dce/${l.id}`}
            >
              Ouvrir
            </Link>
          </p>
          {l.sending > 0 && (
            <SendingBar progress={l} label={`Envoi pour ${l.title}`} />
          )}
        </li>
      ))}
    </ul>
  );
}
