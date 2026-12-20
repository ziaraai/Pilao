"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useState } from "react";

import {
  ConfirmWindow,
  InvoiceStateBadge,
} from "@/components/crm/invoice-actions";
import { Alert, Button, Card, Field, Input, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import { parisToday } from "@/lib/crm-execution";
import { formatCents, formatDate, formatDuration } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import type { Invoice, InvoiceItem, Invoices, ProjectTime } from "@/lib/types";

/** The invoices of a client, a contract, a quote or a work: number, date, TTC, what is left. */
export function InvoiceList({
  items,
  empty,
}: {
  items: InvoiceItem[];
  empty: string;
}) {
  if (items.length === 0)
    return <p className="text-sm text-slate-600">{empty}</p>;
  return (
    <ul className="divide-y divide-slate-100 text-sm">
      {items.map((i) => (
        <li
          key={i.id}
          className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2"
        >
          <span className="min-w-0">
            <Link
              href={`/crm/factures/${i.id}`}
              className="font-semibold text-brand-navy underline"
            >
              {i.number ?? "Brouillon"}
            </Link>{" "}
            <span className="text-slate-700">
              {i.issued_on ? `du ${formatDate(i.issued_on)} · ` : ""}
              {i.title}
            </span>
          </span>
          <span className="flex items-center gap-3">
            <span>{formatCents(i.total_ttc_cents)} TTC</span>
            <InvoiceStateBadge invoice={i} />
          </span>
        </li>
      ))}
    </ul>
  );
}

/** « Factures » on a contract, a work or a client: the list, what is left to collect, and
 * the ways to invoice from there (``actions``). */
export function InvoicesCard({
  query,
  actions,
  children,
  empty,
}: {
  /** ``contract_id=…``, ``project_id=…`` or ``client_id=…`` */
  query: string;
  actions?: ReactNode;
  children?: ReactNode;
  empty: string;
}) {
  const invoices = useApi<Invoices>(`/crm/invoices?filter=all&${query}`);
  const items = invoices.data?.items ?? [];
  const toCollect = items.reduce((sum, i) => sum + i.remaining_cents, 0);
  return (
    <Card title="Factures" color="green" icon="invoice" actions={actions}>
      <div className="space-y-4">
        {children}
        {invoices.error && <Alert tone="danger">{invoices.error}</Alert>}
        {!invoices.data ? (
          <Loading />
        ) : (
          <>
            {toCollect > 0 && (
              <p className="text-sm text-slate-800">
                Reste à encaisser :{" "}
                <strong>{formatCents(toCollect)} TTC</strong>
              </p>
            )}
            <InvoiceList items={items} empty={empty} />
          </>
        )}
      </div>
    </Card>
  );
}

/** « Facturer une période »: the period of the contract that holds the day chosen. */
export function ContractInvoiceForm({ contractId }: { contractId: string }) {
  const router = useRouter();
  const [day, setDay] = useState(parisToday());
  const make = useAction();

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const invoice = await make.run(() =>
      api<Invoice>(`/crm/contracts/${contractId}/invoices`, { json: { day } }),
    );
    if (invoice) router.push(`/crm/factures/${invoice.id}`);
  }

  return (
    <form
      onSubmit={onSubmit}
      className="flex flex-wrap items-end gap-2 rounded-md bg-slate-50 p-3"
    >
      <Field
        label="Facturer la période qui contient le"
        htmlFor="contract-invoice-day"
      >
        <Input
          id="contract-invoice-day"
          type="date"
          value={day}
          onChange={(e) => setDay(e.target.value)}
        />
      </Field>
      <Button type="submit" busy={make.busy} disabled={!day}>
        Facturer une période
      </Button>
      {make.error && (
        <div className="basis-full">
          <Alert tone="danger">{make.error}</Alert>
        </div>
      )}
    </form>
  );
}

/** « Au temps passé »: the hours clocked and the products used between two days, priced with
 * the quote's hour price (else the Profile's rate); dates can be changed before the draft. */
export function ProjectTimeWindow({
  projectId,
  onClose,
}: {
  projectId: string;
  onClose: () => void;
}) {
  const router = useRouter();
  const [range, setRange] = useState<{ start: string; end: string } | null>(
    null,
  );
  const time = useApi<ProjectTime>(
    `/crm/projects/${projectId}/time${range ? `?start=${range.start}&end=${range.end}` : ""}`,
  );
  const start = range?.start ?? time.data?.start ?? "";
  const end = range?.end ?? time.data?.end ?? "";
  const t = time.data;

  return (
    <ConfirmWindow
      id="project-time"
      title="Facturer au temps passé"
      confirmLabel="Préparer le brouillon"
      onConfirm={async () => {
        const invoice = await api<Invoice>(
          `/crm/projects/${projectId}/invoices`,
          { json: { start, end } },
        );
        router.push(`/crm/factures/${invoice.id}`);
      }}
      onClose={onClose}
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label="Du" htmlFor="project-time-start">
          <Input
            id="project-time-start"
            type="date"
            value={start}
            onChange={(e) => setRange({ start: e.target.value, end })}
          />
        </Field>
        <Field label="Au" htmlFor="project-time-end">
          <Input
            id="project-time-end"
            type="date"
            value={end}
            onChange={(e) => setRange({ start, end: e.target.value })}
          />
        </Field>
      </div>
      {time.error && <Alert tone="danger">{time.error}</Alert>}
      {t && (
        <ul className="space-y-1">
          <li>
            Heures pointées : <strong>{formatDuration(t.minutes)}</strong>
            {t.rate_cents != null
              ? ` à ${formatCents(t.rate_cents)} HT de l'heure`
              : " — sans taux horaire : le prix sera à écrire"}
          </li>
          {t.products.map((p) => (
            <li key={p.name}>
              {p.name} : {p.quantity.replace(".", ",")} {p.unit}
              {p.price_cents != null
                ? ` à ${formatCents(p.price_cents)} HT`
                : " — sans prix : à écrire"}
            </li>
          ))}
          {t.minutes === 0 && t.products.length === 0 && (
            <li className="text-amber-800">Rien de pointé sur ces dates.</li>
          )}
        </ul>
      )}
    </ConfirmWindow>
  );
}
