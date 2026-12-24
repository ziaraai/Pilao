"use client";

import Link from "next/link";
import { useState } from "react";

import { AskButton } from "@/components/assistant/ask-button";
import { DocumentLines } from "@/components/dossier/document-lines";
import {
  Alert,
  Badge,
  Button,
  buttonClass,
  Card,
  Loading,
} from "@/components/ui";
import { api } from "@/lib/api";
import {
  documentQuestion,
  missingLines,
  pointsToComplete,
} from "@/lib/document-lines";
import { downloadFile } from "@/lib/files";
import { formatDateTime } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import type { DocumentKind, GeneratedDocument } from "@/lib/types";

/** US-4.5: DC1, DC2, means, references and schedule, pre-filled from the profile; what they
 * lack is answered here (ADR-078). */
export function DocumentsSection({
  bidId,
  onChanged,
}: {
  bidId: string;
  onChanged: () => void;
}) {
  const list = useApi<DocumentKind[]>(`/bids/${bidId}/documents`);
  const again = useAction();

  async function afterProfile() {
    const done = await again.run(() =>
      api(`/bids/${bidId}/missing/regenerate-documents`, { method: "POST" }),
    );
    if (done === undefined) return;
    list.reload();
    onChanged();
  }

  return (
    <Card title="Documents pré-remplis" color="violet">
      <p className="mb-3 text-sm text-slate-600">
        Générés à partir de votre profil et du DCE analysé. Répondez à ce qui
        manque : Pilao l&apos;écrit dans tous les documents qui le demandent.
        Vous relisez et vous signez vous-même.
      </p>
      {(list.error || again.error) && (
        <Alert tone="danger">{list.error || again.error}</Alert>
      )}
      {!list.data ? (
        <Loading />
      ) : (
        <ul className="divide-y divide-slate-200">
          {list.data.map((d) => (
            <DocumentRow
              key={d.kind}
              bidId={bidId}
              doc={d}
              onGenerated={() => {
                list.reload();
                onChanged();
              }}
              onAnswered={(next) => {
                list.setData(next);
                onChanged();
              }}
              onProfile={afterProfile}
            />
          ))}
        </ul>
      )}
    </Card>
  );
}

function DocumentRow({
  bidId,
  doc,
  onGenerated,
  onAnswered,
  onProfile,
}: {
  bidId: string;
  doc: DocumentKind;
  onGenerated: () => void;
  onAnswered: (documents: DocumentKind[]) => void;
  onProfile: () => Promise<void>;
}) {
  const latest = doc.latest;
  const [open, setOpen] = useState(false);
  const generate = useAction();
  const download = useAction();
  const missing = latest ? missingLines(latest).length : 0;
  const panel = `document-${doc.kind}`;
  return (
    <li className="space-y-3 py-4 text-sm">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-60 flex-1 space-y-1">
          <p className="font-medium text-slate-900">{doc.label}</p>
          <p className="text-slate-600">{doc.description}</p>
          {latest && (
            <p className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
              Généré le {formatDateTime(latest.created_at)}
              {missing > 0 ? (
                <Badge tone="warning">{pointsToComplete(missing)}</Badge>
              ) : (
                <Badge tone="ok">complet</Badge>
              )}
            </p>
          )}
          {(generate.error || download.error) && (
            <Alert tone="danger">{generate.error || download.error}</Alert>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            busy={generate.busy}
            aria-label={`${latest ? "Régénérer" : "Générer"} ${doc.label}`}
            onClick={async () => {
              const made = await generate.run(() =>
                api<GeneratedDocument>(`/bids/${bidId}/documents/${doc.kind}`, {
                  method: "POST",
                }),
              );
              if (!made) return;
              if (missingLines(made).length > 0) setOpen(true); // the questions come at once
              onGenerated();
            }}
          >
            {latest ? "Régénérer" : "Générer"}
          </Button>
          {latest?.file_id && (
            <Link
              href={`/fichier/${latest.file_id}`}
              aria-label={`Voir ${doc.label}`}
              className={buttonClass("secondary")}
            >
              Voir
            </Link>
          )}
          {latest?.file_id && (
            <Button
              busy={download.busy}
              aria-label={`Télécharger ${doc.label}`}
              onClick={() =>
                download.run(() => downloadFile(latest.file_id as string))
              }
            >
              Télécharger
            </Button>
          )}
        </div>
      </div>
      {latest && (latest.lines ?? []).length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
            <button
              type="button"
              aria-expanded={open}
              aria-controls={panel}
              aria-label={`${missing > 0 ? "Compléter" : "Voir les lignes de"} ${doc.label}`}
              onClick={() => setOpen(!open)}
              className="min-h-8 text-sm font-semibold text-brand-navy underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-navy"
            >
              {open
                ? "Replier"
                : missing > 0
                  ? "Compléter ici"
                  : "Voir ou corriger les lignes"}
            </button>
            {missing > 0 && (
              <AskButton
                question={documentQuestion(doc.label)}
                label="Compléter avec l'assistant"
              />
            )}
          </div>
          {open && (
            <div id={panel}>
              <DocumentLines
                bidId={bidId}
                name={doc.label}
                latest={latest}
                onAnswered={onAnswered}
                onProfile={onProfile}
              />
            </div>
          )}
        </>
      )}
    </li>
  );
}
