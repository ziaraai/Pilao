"use client";

import Link from "next/link";
import { useState } from "react";

import { MemoirLook } from "@/components/dossier/memoir-look";
import { Alert, Badge, Button, buttonClass, Card } from "@/components/ui";
import { api } from "@/lib/api";
import { downloadFile } from "@/lib/files";
import { formatDateTime } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { exportableMemoir, TO_FILL, type TabId } from "@/lib/dossier";
import type {
  ExportCheck,
  GeneratedDocument,
  Memoir,
  MemoirVersion,
} from "@/lib/types";

type Format = "docx" | "pdf" | "zip" | "frame";

const FORMATS: { format: Format; label: string }[] = [
  { format: "docx", label: "Mémoire Word (.docx)" },
  { format: "pdf", label: "Mémoire PDF" },
  { format: "zip", label: "Dossier complet (.zip)" },
];
const KIND_LABEL: Record<string, string> = {
  memoir_frame_docx: "Mémoire dans le cadre de l'acheteur",
  memoir_docx: "Mémoire Word",
  memoir_pdf: "Mémoire PDF",
  bundle_zip: "Dossier complet",
};

/** US-4.6: Word, PDF, ZIP — after showing what remains to be done (CA4). */
export function ExportCard({
  memoir,
  onChange,
  onOpenChapter,
  onOpenMissing,
}: {
  memoir: Memoir;
  onChange: (m: Memoir) => void;
  /** The chapter lives in the Mémoire tab: open it there. */
  onOpenChapter?: (sectionId: string) => void;
  /** The step « À remplir » (ADR-100). */
  onOpenMissing?: () => void;
}) {
  const list = useApi<GeneratedDocument[]>(
    `/memoirs/${memoir.id}/exports`,
    (docs) => docs.some((d) => d.status === "pending"),
  );
  const [pending, setPending] = useState<{
    format: Format;
    check: ExportCheck;
  } | null>(null);
  const [clicked, setClicked] = useState<Format | null>(null);
  // the buyer's frame, when the DCE holds one (ADR-051): offered first
  const frame = useApi<ExportCheck>(`/memoirs/${memoir.id}/export-check`);
  const frameFile = frame.data?.frame_file ?? null;
  const prepare = useAction();
  const start = useAction();
  const download = useAction();
  const busy = memoir.status === "generating";

  async function launch(format: Format, acknowledged: boolean) {
    const doc = await start.run(() =>
      api<GeneratedDocument>(`/memoirs/${memoir.id}/exports`, {
        method: "POST",
        json: { format, acknowledge_warnings: acknowledged },
      }),
    );
    if (doc) {
      setPending(null);
      list.reload();
    }
  }

  async function ask(format: Format) {
    setClicked(format);
    const check = await prepare.run(() =>
      api<ExportCheck>(`/memoirs/${memoir.id}/export-check`),
    );
    if (!check) return;
    if (check.warnings.length) setPending({ format, check });
    else await launch(format, false);
  }

  return (
    <Card title="Export" color="violet">
      <div className="space-y-4">
        <p className="text-sm text-slate-600">
          Word à votre image, PDF, ou dossier complet avec les pièces
          administratives et vos attestations à jour. Le mémoire reste un
          brouillon : votre entreprise est responsable du contenu et des
          engagements de son offre, que Pilao ne dépose jamais à votre place.
        </p>
        {frameFile && (
          <div className="space-y-2 rounded-md bg-sky-50 p-4 ring-1 ring-sky-200">
            <p className="text-sm text-sky-950">
              Le DCE fournit un <strong>cadre de mémoire à compléter</strong> («{" "}
              {frameFile} »). Le règlement l&apos;exige souvent : Pilao rend le
              fichier de l&apos;acheteur, avec le nom de votre entreprise et
              chaque chapitre placé sous son encadré.
            </p>
            <Button
              disabled={busy || !!pending}
              busy={(prepare.busy || start.busy) && clicked === "frame"}
              onClick={() => ask("frame")}
            >
              Mémoire dans le cadre de l&apos;acheteur (.docx)
            </Button>
          </div>
        )}
        <MemoirLook
          memoir={memoir}
          framed={frameFile !== null}
          onChange={onChange}
        />
        <div className="flex flex-wrap gap-2">
          {FORMATS.map((f) => (
            <Button
              key={f.format}
              variant={
                f.format === "zip" && !frameFile ? "primary" : "secondary"
              }
              disabled={busy || !!pending}
              busy={(prepare.busy || start.busy) && clicked === f.format}
              onClick={() => ask(f.format)}
            >
              {f.label}
            </Button>
          ))}
        </div>
        {busy && (
          <p className="text-xs text-slate-500">
            Disponible à la fin de la rédaction.
          </p>
        )}
        {pending && (
          <div
            role="alertdialog"
            aria-labelledby="export-warnings-title"
            className="space-y-3 rounded-md bg-amber-50 p-4 ring-1 ring-amber-300"
          >
            <h3
              id="export-warnings-title"
              className="text-sm font-semibold text-amber-900"
            >
              Avant d&apos;exporter
            </h3>
            <ul className="ml-4 list-disc space-y-1 text-sm text-amber-950">
              {pending.check.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
            {pending.check.to_complete.length > 0 && (
              <p className="flex flex-wrap gap-2 text-xs">
                {onOpenMissing && (
                  <button
                    type="button"
                    onClick={onOpenMissing}
                    className="min-h-6 font-semibold text-brand-navy underline"
                  >
                    Compléter maintenant
                  </button>
                )}
                Aller au chapitre :
                {pending.check.to_complete.map((c) => (
                  <button
                    key={c.section_id}
                    type="button"
                    onClick={() => onOpenChapter?.(c.section_id)}
                    className="min-h-6 text-brand-navy underline"
                  >
                    {c.title}
                  </button>
                ))}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button
                busy={start.busy}
                onClick={() => launch(pending.format, true)}
              >
                Exporter quand même
              </Button>
              <Button variant="ghost" onClick={() => setPending(null)}>
                Annuler
              </Button>
            </div>
          </div>
        )}
        {(prepare.error || start.error || download.error || list.error) && (
          <Alert tone="danger">
            {prepare.error || start.error || download.error || list.error}
          </Alert>
        )}
        {list.data && list.data.length > 0 && (
          <ul className="divide-y divide-slate-100" aria-live="polite">
            {list.data.map((d) => (
              <li
                key={d.id}
                className="flex flex-wrap items-center gap-3 py-2 text-sm"
              >
                <span className="font-medium">
                  {KIND_LABEL[d.kind] ?? d.kind}
                </span>
                <span className="text-xs text-slate-500">
                  {formatDateTime(d.created_at)}
                </span>
                {!!d.pages &&
                  (memoir.max_pages && d.pages > memoir.max_pages ? (
                    <span className="text-xs font-semibold text-amber-900">
                      {d.pages} pages, pour {memoir.max_pages} autorisées
                    </span>
                  ) : (
                    <span className="text-xs text-slate-500">
                      {d.pages} page{d.pages > 1 ? "s" : ""}
                    </span>
                  ))}
                {d.status === "pending" && (
                  <Badge tone="info">En préparation…</Badge>
                )}
                {d.status === "error" && <Badge tone="danger">Échec</Badge>}
                {d.warnings.length > 0 && d.status === "ready" && (
                  <Badge tone="warning">exporté avec avertissements</Badge>
                )}
                {d.status === "ready" &&
                  d.file_id &&
                  !d.filename?.endsWith(".zip") && (
                    <Link
                      href={`/fichier/${d.file_id}`}
                      aria-label={`Voir ${d.filename ?? ""}`}
                      className={buttonClass("secondary", "ml-auto py-1")}
                    >
                      Voir
                    </Link>
                  )}
                {d.status === "ready" && d.file_id && (
                  <Button
                    className={
                      d.filename?.endsWith(".zip") ? "ml-auto py-1" : "py-1"
                    }
                    busy={download.busy}
                    aria-label={`Télécharger ${d.filename ?? ""}`}
                    onClick={() =>
                      download.run(() => downloadFile(d.file_id as string))
                    }
                  >
                    Télécharger
                  </Button>
                )}
                {d.error && (
                  <p className="w-full text-xs text-red-700">{d.error}</p>
                )}
                {d.kind === "memoir_frame_docx" &&
                  d.status === "ready" &&
                  d.warnings.length > 0 && (
                    <ul className="ml-4 w-full list-disc text-xs text-amber-900">
                      {d.warnings.map((w) => (
                        <li key={w}>{w}</li>
                      ))}
                    </ul>
                  )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}

/** The « Export » tab: the latest drafted memoir's exports (a new draft started with
 * « Nouvelle version » does not hide the previous one), followed while it is being drafted. */
export function ExportTab({
  bidId,
  onOpen,
}: {
  bidId: string;
  onOpen: (tab: TabId, anchor?: string) => void;
}) {
  const versions = useApi<MemoirVersion[]>(`/bids/${bidId}/memoirs`);
  const pick = versions.data ? exportableMemoir(versions.data) : null;
  const memoir = useApi<Memoir>(
    pick ? `/memoirs/${pick.id}` : null,
    (m) => m.status === "generating",
  );
  if (versions.loading && !versions.data) return null;
  if (!pick || !memoir.data) {
    if (pick && memoir.loading) return null;
    return (
      <Card title="Export" color="violet">
        <div className="flex flex-col items-start gap-3">
          <p className="text-sm text-slate-700">
            Rédigez d&apos;abord le mémoire technique : l&apos;export réunit le
            mémoire, les documents pré-remplis et vos attestations.
          </p>
          <Button onClick={() => onOpen("memoire")}>
            Ouvrir l&apos;onglet Mémoire
          </Button>
        </div>
      </Card>
    );
  }
  const latest = Math.max(...(versions.data ?? []).map((v) => v.version));
  return (
    <div className="space-y-3">
      {pick.version < latest && (
        <p className="text-sm text-slate-600">
          Version {pick.version} du mémoire, la dernière rédigée (la version{" "}
          {latest} est en préparation).
        </p>
      )}
      <ExportCard
        memoir={memoir.data}
        onChange={memoir.setData}
        onOpenChapter={(id) => onOpen("memoire", `chapter-${id}`)}
        onOpenMissing={() => onOpen("remplir", TO_FILL)}
      />
    </div>
  );
}
