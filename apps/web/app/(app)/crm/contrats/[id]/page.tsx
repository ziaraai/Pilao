"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import {
  ContractFlagBadges,
  ContractStatusBadge,
} from "@/components/crm/contract-badges";
import { ContractForm } from "@/components/crm/contract-form";
import { ScheduleCard } from "@/components/crm/contract-schedule";
import { ContractFollowUpCard } from "@/components/crm/follow-up";
import { PickItemsCard } from "@/components/crm/pick-items";
import {
  ContractInvoiceForm,
  InvoicesCard,
} from "@/components/crm/invoice-cards";
import { useSeesPrices } from "@/components/prices-only";
import { Alert, Button, Card, Loading, PageTitle } from "@/components/ui";
import { BILLING_LABELS, frequencyText } from "@/lib/crm";
import { formatCents, formatDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { CrmContract } from "@/lib/types";

/** The term and the notice, said plainly: what to do, and by when. */
function TermText({ contract: c }: { contract: CrmContract }) {
  if (!c.term_end)
    return (
      <p className="text-sm text-slate-700">
        Contrat sans échéance : aucune date de résiliation à surveiller.
      </p>
    );
  if (!c.tacit_renewal)
    return (
      <p className="text-sm text-slate-800">
        Le contrat se termine le <strong>{formatDate(c.term_end)}</strong>, sans
        reconduction.
      </p>
    );
  return (
    <p className="text-sm text-slate-800">
      Reconduction tacite le <strong>{formatDate(c.term_end)}</strong>. Pour
      arrêter (ou renégocier), la résiliation doit partir au plus tard le{" "}
      <strong>{formatDate(c.notice_deadline)}</strong> (préavis de{" "}
      {c.notice_days} jours).
    </p>
  );
}

export default function ContractPage() {
  const { id } = useParams<{ id: string }>();
  const contract = useApi<CrmContract>(`/crm/contracts/${id}`);
  const [editing, setEditing] = useState(false);
  const [round, setRound] = useState(0);
  const seesPrices = useSeesPrices();

  if (contract.error && !contract.data)
    return <Alert tone="danger">{contract.error}</Alert>;
  const c = contract.data;
  if (!c) return <Loading />;

  return (
    <div className="space-y-6">
      <p>
        <Link
          href="/crm/contrats"
          className="text-sm text-brand-navy underline"
        >
          ← Tous les contrats
        </Link>
      </p>
      <PageTitle
        title={`Contrat n° ${c.number}`}
        subtitle={`${c.client_name} — ${c.title}`}
        icon="contracts"
        color="green"
        actions={
          <Link
            href={`/crm/clients/${c.client_id}`}
            className="text-sm font-semibold text-brand-navy underline"
          >
            Fiche du client
          </Link>
        }
      />
      <Card title="Le contrat" color="green">
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <ContractStatusBadge status={c.status} />
            <ContractFlagBadges flags={c.flags} />
          </div>
          {c.status === "active" && <TermText contract={c} />}
          <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[auto_1fr]">
            <dt className="text-slate-600">Adresse d&apos;intervention</dt>
            <dd>{c.site_name ?? "Celle du client"}</dd>
            <dt className="text-slate-600">Fréquence</dt>
            <dd>
              {frequencyText(
                c.frequency_count,
                c.frequency_period,
                c.frequency_note,
              )}
            </dd>
            {seesPrices && (
              <>
                <dt className="text-slate-600">Prix par an</dt>
                <dd className="font-semibold">
                  {formatCents(c.annual_price_cents)} HT
                </dd>
                <dt className="text-slate-600">Facturation</dt>
                <dd>{BILLING_LABELS[c.billing]}</dd>
              </>
            )}
            <dt className="text-slate-600">Début</dt>
            <dd>{formatDate(c.starts_on)}</dd>
            <dt className="text-slate-600">Échéance</dt>
            <dd>{formatDate(c.term_end)}</dd>
            {c.notes && (
              <>
                <dt className="text-slate-600">Remarques</dt>
                <dd className="whitespace-pre-line">{c.notes}</dd>
              </>
            )}
          </dl>
          {((c.quote_id && seesPrices) || c.bid_id) && (
            <p className="text-sm text-slate-700">
              Vient{" "}
              {c.quote_id && seesPrices ? (
                <Link
                  href={`/crm/devis/${c.quote_id}`}
                  className="text-brand-navy underline"
                >
                  du devis accepté
                </Link>
              ) : (
                <Link
                  href={`/dossiers/${c.bid_id}`}
                  className="text-brand-navy underline"
                >
                  du marché gagné
                </Link>
              )}
              .
            </p>
          )}
        </div>
      </Card>
      <ScheduleCard
        contractId={c.id}
        status={c.status}
        onChanged={() => setRound((r) => r + 1)}
      />
      <PickItemsCard contractId={c.id} />
      <ContractFollowUpCard key={round} contractId={c.id} />
      {seesPrices && (
        <>
          {" "}
          <InvoicesCard
            query={`contract_id=${c.id}`}
            empty="Aucune facture : chaque nuit, Pilao prépare le brouillon d'une période due."
          >
            <ContractInvoiceForm contractId={c.id} />
          </InvoicesCard>
          <Card
            title="Modifier le contrat"
            color="green"
            actions={
              !editing && (
                <Button variant="secondary" onClick={() => setEditing(true)}>
                  Modifier
                </Button>
              )
            }
          >
            {editing ? (
              <ContractForm
                contract={c}
                onSaved={(next) => {
                  contract.setData(next);
                  setEditing(false);
                }}
                onCancel={() => setEditing(false)}
              />
            ) : (
              <p className="text-sm text-slate-700">
                Prix, fréquence, dates, préavis, état (actif, en pause, arrêté).
              </p>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
