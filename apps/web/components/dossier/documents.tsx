"use client";

import Link from "next/link";
import { type ReactNode, useEffect, useState } from "react";

import { AskButton } from "@/components/assistant/ask-button";
import { DocumentLines } from "@/components/dossier/document-lines";
import { RequiredPieces } from "@/components/dossier/pieces";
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
import type { TabId } from "@/lib/dossier";
import { downloadFile } from "@/lib/files";
import { formatCents, formatDateTime } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { rowKey } from "@/lib/pieces";
import type {
  Commitment,
  DocumentKind,
  GeneratedDocument,
  RequiredPiece,
} from "@/lib/types";

const ACTS = "commitment"; // the acts together, when the piece does not say which one

/** US-4.5: the pieces the RC asks for, then the documents Pilao fills: the buyer's act
 * (ADR-098), DC1, DC2, means, references and schedule; what they lack is answered here
 * (ADR-078). */
export function DocumentsSection({
  bidId,
  pieces,
  onStep,
  onChanged,
}: {
  bidId: string;
  /** Read by the page: the analysis shows the same states. */
  pieces?: RequiredPiece[];
  onStep: (step: TabId) => void;
  onChanged: () => void;
}) {
  const list = useApi<DocumentKind[]>(`/bids/${bidId}/documents`);
  const acts = useApi<Commitment[]>(`/bids/${bidId}/commitments`);
  const again = useAction();
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [others, setOthers] = useState(false); // the acts of the other lots
  const [target, setTarget] = useState<{ key: string; n: number }>();

  useEffect(() => {
    if (!target) return;
    document
      .getElementById(`ligne-${target.key}`)
      ?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [target]);

  function changed() {
    list.reload();
    acts.reload();
    onChanged();
  }

  const setRow = (key: string, shown: boolean) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (shown) next.add(key);
      else next.delete(key);
      return next;
    });

  function go(key: string) {
    setRow(key, true);
    setTarget((prev) => ({ key, n: (prev?.n ?? 0) + 1 }));
  }

  async function afterProfile() {
    const done = await again.run(() =>
      api(`/bids/${bidId}/missing/regenerate-documents`, { method: "POST" }),
    );
    if (done !== undefined) changed();
  }

  /** What every row shares: its panel, and what follows a change. */
  const row = (key: string) => ({
    id: key,
    bidId,
    open: open.has(key),
    onToggle: () => setRow(key, !open.has(key)),
    onMade: (made: GeneratedDocument) => {
      if (missingLines(made).length > 0) setRow(key, true); // the questions come at once
      changed();
    },
    onAnswered: (next: DocumentKind[]) => {
      list.setData(next);
      acts.reload();
      onChanged();
    },
    onProfile: afterProfile,
  });

  const ours = (acts.data ?? []).filter((a) => !a.other_lot || a.latest);
  const elsewhere = (acts.data ?? []).filter((a) => a.other_lot && !a.latest);
  const shownActs = others ? [...ours, ...elsewhere] : ours;

  return (
    <div className="space-y-4">
      {!!pieces?.length && (
        <RequiredPieces
          bidId={bidId}
          pieces={pieces}
          onRow={go}
          onStep={onStep}
          onFilled={(part) => {
            changed();
            if (part) go(rowKey(part));
          }}
        />
      )}
      <Card title="Documents remplis par Pilao" color="violet">
        <p className="mb-3 text-sm text-slate-600">
          Remplis à partir de votre profil, du DCE analysé et de vos prix.
          Répondez à ce qui manque : Pilao l&apos;écrit dans tous les documents
          qui le demandent. Vous relisez et vous signez vous-même.
        </p>
        {(list.error || acts.error || again.error) && (
          <Alert tone="danger">{list.error || acts.error || again.error}</Alert>
        )}
        {!list.data || !acts.data ? (
          !list.error && !acts.error && <Loading />
        ) : (
          <>
            {acts.data.length > 0 && (
              <ul
                id={`ligne-${ACTS}`}
                aria-label="Actes d'engagement"
                className="scroll-mt-4 divide-y divide-slate-200 border-b border-slate-200"
              >
                {shownActs.map((act) => (
                  <ActRow
                    key={act.dce_file_id}
                    act={act}
                    {...row(act.dce_file_id)}
                  />
                ))}
                {elsewhere.length > 0 && (
                  <li className="py-2">
                    <Button variant="ghost" onClick={() => setOthers(!others)}>
                      {others
                        ? "Masquer les actes des autres lots"
                        : `Voir les actes des autres lots (${elsewhere.length})`}
                    </Button>
                  </li>
                )}
              </ul>
            )}
            <ul
              aria-label="Documents de candidature"
              className="divide-y divide-slate-200"
            >
              {list.data.map((d) => (
                <MadeDocument
                  key={d.kind}
                  {...row(d.kind)}
                  label={d.label}
                  latest={d.latest}
                  verbs={["Générer", "Régénérer"]}
                  make={() =>
                    api<GeneratedDocument>(
                      `/bids/${bidId}/documents/${d.kind}`,
                      { method: "POST" },
                    )
                  }
                >
                  <p className="text-slate-600">{d.description}</p>
                </MadeDocument>
              ))}
            </ul>
          </>
        )}
      </Card>
    </div>
  );
}

type Row = {
  id: string;
  bidId: string;
  open: boolean;
  onToggle: () => void;
  onMade: (made: GeneratedDocument) => void;
  onAnswered: (documents: DocumentKind[]) => void;
  onProfile: () => Promise<void>;
};

/** The buyer's own « acte d'engagement »: Pilao writes in it, never changes its text. */
function ActRow({ act, ...row }: { act: Commitment } & Row) {
  const fix = useAction();
  const fill = () =>
    api<Commitment>(`/bids/${row.bidId}/commitments/${act.dce_file_id}`, {
      method: "POST",
    });
  const amount = act.amount;

  /** The amount of the price file again: an amount typed by hand is taken back first. */
  async function follow() {
    const key = amount?.typed_key;
    if (key) {
      const next = await fix.run(() =>
        api<DocumentKind[]>(`/bids/${row.bidId}/documents/answers`, {
          method: "PUT",
          json: { answers: [{ key, answer: null, keep: false }] },
        }),
      );
      if (next) row.onAnswered(next);
      return;
    }
    const made = await fix.run(fill);
    if (made?.latest) row.onMade(made.latest);
  }

  return (
    <MadeDocument
      {...row}
      label={`Acte d'engagement : ${act.name}`}
      latest={act.latest}
      verbs={["Remplir", "Refaire"]}
      toSign
      make={async () => (await fill()).latest}
    >
      <p className="text-slate-600">
        {act.other_lot && "Un lot auquel vous ne répondez pas. "}
        Le document de l&apos;acheteur, rempli sans changer son texte.{" "}
        <Link
          href={`/fichier/${act.file_id}`}
          className="text-brand-navy underline"
        >
          Voir l&apos;original
        </Link>
      </p>
      {act.latest?.prices_hidden && (
        <p className="text-slate-600">
          Il contient vos prix : il s&apos;ouvre avec un compte qui les voit.
        </p>
      )}
      {amount?.state === "same" && (
        <p className="text-slate-600">
          Montant : {formatCents(amount.act_ht_cents)} HT, comme dans votre
          fichier de prix ({amount.price_file}).
        </p>
      )}
      {amount?.state === "gap" && (
        <Alert tone="danger">
          <p>{amount.note}</p>
          <Button
            variant="secondary"
            className="mt-2"
            busy={fix.busy}
            onClick={follow}
          >
            Reprendre le montant du fichier de prix
          </Button>
        </Alert>
      )}
      {amount?.note && amount.state !== "gap" && (
        <Alert tone="info">{amount.note}</Alert>
      )}
      {fix.error && <Alert tone="danger">{fix.error}</Alert>}
      {act.latest && act.notes.length > 0 && (
        <div className="text-slate-600">
          <p className="font-medium text-slate-800">Il vous reste à faire :</p>
          <ul className="list-disc pl-5">
            {act.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </div>
      )}
    </MadeDocument>
  );
}

function MadeDocument({
  id,
  bidId,
  label,
  latest,
  verbs,
  toSign = false,
  open,
  make,
  onToggle,
  onMade,
  onAnswered,
  onProfile,
  children,
}: Row & {
  label: string;
  latest: GeneratedDocument | null;
  /** The first time, then again. */
  verbs: [string, string];
  /** Nothing is missing: it still has to be read again and signed. */
  toSign?: boolean;
  make: () => Promise<GeneratedDocument | null>;
  children: ReactNode;
}) {
  const generate = useAction();
  const download = useAction();
  const missing = latest ? missingLines(latest).length : 0;
  const panel = `document-${id}`;
  const verb = verbs[latest ? 1 : 0];
  return (
    <li id={`ligne-${id}`} className="scroll-mt-4 space-y-3 py-4 text-sm">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-60 flex-1 space-y-1.5">
          <p className="font-medium break-words text-slate-900">{label}</p>
          {children}
          {latest && (
            <p className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
              Généré le {formatDateTime(latest.created_at)}
              {missing > 0 ? (
                <Badge tone="warning">{pointsToComplete(missing)}</Badge>
              ) : (
                <Badge tone="ok">
                  {toSign ? "à relire et à signer" : "complet"}
                </Badge>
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
            aria-label={`${verb} ${label}`}
            onClick={async () => {
              const made = await generate.run(make);
              if (made) onMade(made);
            }}
          >
            {verb}
          </Button>
          {latest?.file_id && (
            <Link
              href={`/fichier/${latest.file_id}`}
              aria-label={`Voir ${label}`}
              className={buttonClass("secondary")}
            >
              Voir
            </Link>
          )}
          {latest?.file_id && (
            <Button
              busy={download.busy}
              aria-label={`Télécharger ${label}`}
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
              aria-label={`${missing > 0 ? "Compléter" : "Voir les lignes de"} ${label}`}
              onClick={onToggle}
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
                question={documentQuestion(label)}
                label="Compléter avec l'assistant"
              />
            )}
          </div>
          {open && (
            <div id={panel}>
              <DocumentLines
                bidId={bidId}
                name={label}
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
