"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { ConfirmWindow } from "@/components/crm/invoice-actions";
import { InvoiceList } from "@/components/crm/invoice-cards";
import { Alert, Button, Card, Field, Input, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import { formatCents, parseEuros } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import {
  QUOTE_PART_LABELS,
  parsePercent,
  percentInput,
  quotePartPreview,
} from "@/lib/invoices";
import type { Invoice, QuoteBilling, QuotePart } from "@/lib/types";

const PART_HINTS: Record<QuotePart, string> = {
  advance:
    "Une part avant les travaux : un pourcentage du devis ou un montant.",
  progress:
    "L'avancement global des travaux : la facture prend la part faite, moins ce qui est déjà facturé.",
  balance: "Ce qui reste du devis, une fois tout le reste facturé.",
};

/** « Acompte », « Situation » or « Solde » of an accepted quote, with the amount shown as
 * typed; the draft is made by the server, which checks it against what is left. */
export function QuoteBillingWindow({
  quoteId,
  billing,
  onClose,
}: {
  quoteId: string;
  billing: QuoteBilling;
  onClose: () => void;
}) {
  const router = useRouter();
  const [part, setPart] = useState<QuotePart>(
    billing.invoiced_cents + billing.drafts_cents > 0 ? "progress" : "advance",
  );
  const [byAmount, setByAmount] = useState(false);
  const [percent, setPercent] = useState(
    percentInput(billing.deposit_bp ?? 0) || "30",
  );
  const [amount, setAmount] = useState("");
  const agreed = billing.agreed_cents ?? 0;
  const invoiced = billing.invoiced_cents + billing.drafts_cents;
  const percentBp = parsePercent(percent);
  const amountCents = parseEuros(amount);
  const usesAmount = part === "advance" && byAmount;
  const valid =
    part === "balance" ||
    (usesAmount
      ? amountCents != null && amountCents > 0
      : percentBp != null && percentBp >= 1 && percentBp <= 10000);
  const preview = valid
    ? quotePartPreview(
        {
          part,
          percentBp: usesAmount ? null : percentBp,
          amountCents: usesAmount ? amountCents : null,
        },
        { agreed, invoiced },
      )
    : null;

  return (
    <ConfirmWindow
      id="quote-billing"
      title="Facturer le devis"
      confirmLabel="Préparer le brouillon"
      disabled={preview == null || preview <= 0}
      onConfirm={async () => {
        const invoice = await api<Invoice>(`/crm/quotes/${quoteId}/invoices`, {
          json: {
            part,
            percent_bp: part === "balance" || usesAmount ? null : percentBp,
            amount_cents: usesAmount ? amountCents : null,
          },
        });
        router.push(`/crm/factures/${invoice.id}`);
      }}
      onClose={onClose}
    >
      <div
        role="radiogroup"
        aria-label="Que facturer ?"
        className="flex flex-wrap gap-2"
      >
        {(["advance", "progress", "balance"] as const).map((p) => (
          <button
            key={p}
            type="button"
            role="radio"
            aria-checked={part === p}
            onClick={() => setPart(p)}
            className={`rounded-full px-3 py-1.5 text-sm font-medium ring-1 ring-inset ${part === p ? "bg-brand-navy text-white ring-brand-navy" : "bg-white text-slate-800 ring-slate-300 hover:bg-slate-50"}`}
          >
            {QUOTE_PART_LABELS[p]}
          </button>
        ))}
      </div>
      <p className="text-slate-700">{PART_HINTS[part]}</p>
      {part === "advance" && (
        <div className="flex flex-wrap gap-4 text-sm">
          <label className="flex items-center gap-1.5">
            <input
              type="radio"
              name="advance-way"
              checked={!byAmount}
              onChange={() => setByAmount(false)}
            />
            En pourcentage
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="radio"
              name="advance-way"
              checked={byAmount}
              onChange={() => setByAmount(true)}
            />
            En montant
          </label>
        </div>
      )}
      {part !== "balance" &&
        (usesAmount ? (
          <Field label="Montant HT (€)" htmlFor="quote-billing-amount">
            <Input
              id="quote-billing-amount"
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          </Field>
        ) : (
          <Field
            label={
              part === "progress"
                ? "Avancement global des travaux (%)"
                : "Part du devis (%)"
            }
            htmlFor="quote-billing-percent"
          >
            <Input
              id="quote-billing-percent"
              inputMode="decimal"
              value={percent}
              onChange={(e) => setPercent(e.target.value)}
            />
          </Field>
        ))}
      <p className="rounded-md bg-slate-50 px-3 py-2 ring-1 ring-inset ring-slate-200">
        {preview == null ? (
          "Écrivez un pourcentage entre 1 et 100, ou un montant."
        ) : preview <= 0 ? (
          <span className="text-red-700">
            Rien à facturer : c&apos;est déjà facturé.
          </span>
        ) : (
          <>
            Montant de la facture : <strong>{formatCents(preview)} HT</strong>
            {billing.remaining_cents != null &&
              preview > billing.remaining_cents && (
                <span className="block text-red-700">
                  Plus que le reste à facturer (
                  {formatCents(billing.remaining_cents)}).
                </span>
              )}
          </>
        )}
      </p>
    </ConfirmWindow>
  );
}

/** « Convenu · Déjà facturé · Reste à facturer » of an accepted quote, its invoices, and
 * « Facturer » (acompte, situation, solde). */
export function QuoteBillingCard({ quoteId }: { quoteId: string }) {
  const billing = useApi<QuoteBilling>(`/crm/quotes/${quoteId}/billing`);
  const [open, setOpen] = useState(false);
  const b = billing.data;
  const ready = b?.agreed_cents != null;

  return (
    <Card
      title="Facturation du devis"
      color="green"
      icon="invoice"
      actions={ready && <Button onClick={() => setOpen(true)}>Facturer</Button>}
    >
      {billing.error && <Alert tone="danger">{billing.error}</Alert>}
      {!b ? (
        <Loading />
      ) : (
        <div className="space-y-4">
          {b.agreed_cents == null ? (
            <p className="text-sm text-slate-700">
              Ce devis n&apos;a pas de total (prix unitaires) : facturez-le par
              une facture libre.
            </p>
          ) : (
            <dl className="grid grid-cols-3 gap-3 text-sm">
              <div className="rounded-md bg-slate-50 p-3 ring-1 ring-inset ring-slate-200">
                <dt className="text-slate-600">Convenu</dt>
                <dd className="text-base font-bold">
                  {formatCents(b.agreed_cents)} HT
                </dd>
              </div>
              <div className="rounded-md bg-slate-50 p-3 ring-1 ring-inset ring-slate-200">
                <dt className="text-slate-600">Déjà facturé</dt>
                <dd className="text-base font-bold">
                  {formatCents(b.invoiced_cents)} HT
                </dd>
                {b.drafts_cents > 0 && (
                  <dd className="text-xs text-slate-600">
                    + {formatCents(b.drafts_cents)} en brouillon
                  </dd>
                )}
              </div>
              <div className="rounded-md bg-emerald-50 p-3 ring-1 ring-inset ring-emerald-200">
                <dt className="text-slate-600">Reste à facturer</dt>
                <dd className="text-base font-bold">
                  {formatCents(b.remaining_cents)} HT
                </dd>
              </div>
            </dl>
          )}
          <InvoiceList
            items={b.invoices}
            empty="Aucune facture sur ce devis."
          />
        </div>
      )}
      {open && b && (
        <QuoteBillingWindow
          quoteId={quoteId}
          billing={b}
          onClose={() => setOpen(false)}
        />
      )}
    </Card>
  );
}
