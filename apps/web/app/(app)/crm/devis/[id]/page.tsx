"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { AssistantNote } from "@/components/crm/assistant-note";
import { ConfirmWindow } from "@/components/crm/invoice-actions";
import { QuoteBillingCard } from "@/components/crm/quote-billing";
import { QuoteEditor } from "@/components/crm/quote-editor";
import { signedByClient } from "@/components/crm/quote-client";
import { QuoteStagePanel } from "@/components/crm/quote-stage";
import { Alert, Button, Card, Loading, PageTitle } from "@/components/ui";
import { apiDone } from "@/lib/api";
import { vatLabel } from "@/lib/consultation";
import { roundHalfUp } from "@/lib/invoices";
import { marginText, validUntilText } from "@/lib/crm";
import { parisToday } from "@/lib/crm-execution";
import { formatCents, formatDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { CrmQuote } from "@/lib/types";
import { useMadeFile } from "@/lib/use-made-file";

function Totals({ quote }: { quote: CrmQuote }) {
  return (
    <dl className="grid gap-x-6 gap-y-1 text-sm grid-cols-[7.5rem_minmax(0,1fr)] sm:grid-cols-[auto_1fr]">
      {quote.total_ht_cents == null ? (
        <>
          <dt className="text-slate-600">Montant</dt>
          <dd>Prix unitaires (selon les quantités commandées)</dd>
        </>
      ) : (
        <>
          <dt className="text-slate-600">Total HT</dt>
          <dd className="font-semibold">
            {formatCents(quote.total_ht_cents)}
            {!quote.bid_id && (
              <span className="ml-3 font-normal text-slate-700">
                Marge : {marginText(quote.margin_bp, quote.costs_missing)}
                <span className="block text-xs text-slate-500 sm:ml-0 sm:inline sm:pl-2">
                  (pour vous seulement, jamais sur le devis)
                </span>
              </span>
            )}
          </dd>
          <dt className="text-slate-600">TVA {vatLabel(quote.vat_bp)}</dt>
          <dd>{formatCents(quote.vat_cents)}</dd>
          <dt className="text-slate-600">Total TTC</dt>
          <dd className="font-semibold">
            {formatCents(quote.total_ttc_cents)}
          </dd>
          {!!quote.deposit_bp && quote.total_ttc_cents != null && (
            <>
              <dt className="text-slate-600">
                Acompte {vatLabel(quote.deposit_bp)}
              </dt>
              <dd>
                {formatCents(
                  roundHalfUp(
                    (quote.total_ttc_cents * quote.deposit_bp) / 10000,
                  ),
                )}{" "}
                TTC à la commande
              </dd>
            </>
          )}
        </>
      )}
      {quote.options_total_cents > 0 && (
        <>
          <dt className="text-slate-600">Options (hors total)</dt>
          <dd>{formatCents(quote.options_total_cents)} HT</dd>
        </>
      )}
      {quote.valid_until && (
        <>
          <dt className="text-slate-600">Valable jusqu&apos;au</dt>
          <dd>{formatDate(quote.valid_until)}</dd>
        </>
      )}
    </dl>
  );
}

export default function QuotePage() {
  const { id } = useParams<{ id: string }>();
  const quote = useApi<CrmQuote>(
    `/crm/quotes/${id}`,
    (q) => q.status === "drafting",
  );
  const router = useRouter();
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const download = useMadeFile(`/crm/quotes/${id}/download`);
  const answeredAt = quote.data?.client?.answered_at;

  useEffect(() => {
    // read here: the client's answer leaves « À traiter » (ADR-093)
    if (answeredAt)
      void apiDone(`/crm/quotes/${id}/seen`, { method: "POST" }).catch(
        () => undefined, // it stays in the list until the next visit
      );
  }, [id, answeredAt]);

  if (quote.error && !quote.data)
    return <Alert tone="danger">{quote.error}</Alert>;
  const q = quote.data;
  if (!q) return <Loading />;
  const updated = (next: CrmQuote) => {
    quote.setData(next);
    quote.reload();
  };

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <p>
        <Link href="/crm/devis" className="text-sm text-brand-navy underline">
          ← Tous les devis
        </Link>
      </p>
      <PageTitle
        title={`Devis n° ${q.number}`}
        subtitle={[
          q.client_name,
          q.title,
          // only while an answer is awaited: an accepted quote no longer expires
          q.stage === "draft" || q.stage === "sent"
            ? validUntilText(q.valid_until, parisToday())
            : "",
        ]
          .filter(Boolean)
          .join(" — ")}
        icon="quotes"
        color="green"
        actions={
          q.client_id && (
            <Link
              href={`/crm/clients/${q.client_id}`}
              className="text-sm font-semibold text-brand-navy underline"
            >
              Fiche du client
            </Link>
          )
        }
      />

      {q.by_assistant && q.stage === "draft" && <AssistantNote what="devis" />}

      <Card title="Le devis" color="green">
        <div className="space-y-5">
          {q.status === "drafting" && (
            <Alert tone="info">
              Le document se prépare : il sera prêt dans quelques secondes.
            </Alert>
          )}
          {q.status === "error" && (
            <Alert tone="danger">
              {q.error ??
                "Le document n'a pas pu être préparé : enregistrez de nouveau."}
            </Alert>
          )}
          <Totals quote={q} />
          {q.status === "ready" && (
            <div className="flex flex-wrap gap-2">
              <Button
                busy={download.busy}
                disabled={!q.has_pdf}
                onClick={() => download.see()}
              >
                Voir
              </Button>
              <Button
                variant="secondary"
                busy={download.busy}
                disabled={!q.has_pdf}
                onClick={() => download.save()}
              >
                Télécharger le PDF
              </Button>
              <Button
                variant="secondary"
                onClick={() => download.save({ format: "docx" })}
              >
                Télécharger le Word
              </Button>
            </div>
          )}
          {q.status === "ready" && !q.has_pdf && (
            <p className="text-xs text-amber-800">
              Le PDF n&apos;a pas pu être fait : téléchargez le Word et
              enregistrez-le en PDF.
            </p>
          )}
          {q.source_file_id && (
            <p className="text-sm text-slate-700">
              Devis importé :{" "}
              <Link
                href={`/fichier/${q.source_file_id}`}
                className="font-semibold text-brand-navy underline"
              >
                voir le fichier d&apos;origine
              </Link>
            </p>
          )}
          {download.error && <Alert tone="danger">{download.error}</Alert>}
          <div className="border-t border-slate-100 pt-4">
            <QuoteStagePanel quote={q} onChanged={updated} />
          </div>
        </div>
      </Card>

      {q.stage === "accepted" && <QuoteBillingCard quoteId={q.id} />}

      {q.bid_id ? (
        <Card title="Devis d'une consultation" color="slate">
          <p className="text-sm text-slate-700">
            Ce devis vient d&apos;un dossier : ses prix et ses lignes se
            modifient dans le dossier.
          </p>
          <Link
            href={`/dossiers/${q.bid_id}`}
            className="mt-3 inline-block text-sm font-semibold text-brand-navy underline"
          >
            Modifier dans le dossier
          </Link>
        </Card>
      ) : (
        <Card
          title="Modifier le devis"
          color="green"
          actions={
            !editing && (
              <div className="flex flex-wrap gap-2">
                {q.stage === "draft" && (
                  <Button variant="danger" onClick={() => setDeleting(true)}>
                    Supprimer le brouillon
                  </Button>
                )}
                {!signedByClient(q) && (
                  <Button variant="secondary" onClick={() => setEditing(true)}>
                    Modifier
                  </Button>
                )}
              </div>
            )
          }
        >
          {editing ? (
            <QuoteEditor
              quote={q}
              onSaved={(next) => {
                setEditing(false);
                updated(next);
              }}
            />
          ) : (
            <p className="text-sm text-slate-700">
              {q.added_lines?.length ?? 0} ligne(s).{" "}
              {signedByClient(q)
                ? "Le client a signé ce devis : pour le changer, remettez-le en brouillon ou copiez-le."
                : "Modifier le devis prépare de nouveau son document."}
            </p>
          )}
        </Card>
      )}
      {deleting && (
        <ConfirmWindow
          id="quote-delete"
          title="Supprimer le brouillon"
          confirmLabel="Supprimer le brouillon"
          danger
          onConfirm={async () => {
            await apiDone(`/crm/quotes/${id}`, { method: "DELETE" });
            router.replace("/crm/devis");
          }}
          onClose={() => setDeleting(false)}
        >
          <p>Le brouillon et ses documents sont supprimés.</p>
        </ConfirmWindow>
      )}
    </div>
  );
}
