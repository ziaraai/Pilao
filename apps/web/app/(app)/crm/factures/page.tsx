"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { StatTile } from "@/components/blocks";
import { InvoiceStateBadge } from "@/components/crm/invoice-actions";
import {
  Alert,
  Card,
  Empty,
  Field,
  Input,
  Loading,
  PageTitle,
  tableHead,
  tableRow,
} from "@/components/ui";
import { API_URL } from "@/lib/api";
import { parisToday } from "@/lib/crm-execution";
import { formatCents, formatDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { INVOICE_FILTERS, invoicesPath } from "@/lib/invoices";
import type { Invoices } from "@/lib/types";

const GRID =
  "md:grid-cols-[8rem_minmax(0,1fr)_6rem_6rem_7rem_7rem_minmax(7rem,auto)]";

function AccountingExport() {
  const today = parisToday();
  const [start, setStart] = useState(`${today.slice(0, 4)}-01-01`);
  const [end, setEnd] = useState(today);
  const ok = Boolean(start && end && start <= end);
  const href = (query: string) =>
    `${API_URL}/crm/invoices/accounting?from=${start}&to=${end}&${query}`;
  const link =
    "rounded-md bg-white px-3 py-1.5 text-sm font-semibold text-brand-navy ring-1 ring-inset ring-slate-400 hover:bg-slate-50";

  return (
    <details className="rounded-lg border border-slate-300 bg-white p-4 shadow-sm">
      <summary className="cursor-pointer text-sm font-semibold text-brand-navy">
        Export comptable
      </summary>
      <div className="mt-3 space-y-3">
        <p className="text-sm text-slate-700">
          Pour votre comptable : les ventes par taux de TVA et les encaissements
          d&apos;une période (un an au plus).
        </p>
        <div className="grid max-w-md grid-cols-2 gap-3">
          <Field label="Du" htmlFor="accounting-from">
            <Input
              id="accounting-from"
              type="date"
              value={start}
              onChange={(e) => setStart(e.target.value)}
            />
          </Field>
          <Field label="Au" htmlFor="accounting-to">
            <Input
              id="accounting-to"
              type="date"
              value={end}
              onChange={(e) => setEnd(e.target.value)}
            />
          </Field>
        </div>
        {ok ? (
          <div className="flex flex-wrap gap-2">
            <a className={link} href={href("format=xlsx")}>
              Excel
            </a>
            <a className={link} href={href("format=csv&part=sales")}>
              Ventes (CSV)
            </a>
            <a className={link} href={href("format=csv&part=payments")}>
              Encaissements (CSV)
            </a>
          </div>
        ) : (
          <p className="text-sm text-red-700">
            Choisissez une période dont la fin suit le début.
          </p>
        )}
      </div>
    </details>
  );
}

function InvoicesList() {
  const params = useSearchParams();
  const [filter, setFilter] = useState(params.get("filtre") ?? "toutes");
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setQ(typed), 300);
    return () => clearTimeout(timer);
  }, [typed]);
  const path = invoicesPath(filter, q);
  const invoices = useApi<Invoices>(path);
  const stats = invoices.data?.stats;

  return (
    <div className="space-y-6">
      <PageTitle
        title="Factures"
        subtitle="Ce qui reste à facturer, à encaisser, et ce qui est en retard."
        icon="invoice"
        color="green"
        actions={
          <div className="flex flex-wrap gap-2">
            <a
              href={`${API_URL}${path.replace("/crm/invoices?", "/crm/invoices/export.xlsx?")}`}
              className="rounded-lg bg-white px-4 py-2 text-sm font-semibold text-brand-navy ring-1 ring-inset ring-slate-400 hover:bg-slate-50"
            >
              Exporter
            </a>
            <Link
              href="/crm/factures/nouvelle"
              className="rounded-lg bg-brand-navy px-4 py-2 text-sm font-semibold text-white hover:opacity-90"
            >
              Nouvelle facture
            </Link>
          </div>
        }
      />
      {stats && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatTile
            label="À facturer"
            value={formatCents(stats.draft_ht_cents)}
            sub={`HT · ${stats.draft_count} brouillon(s)`}
          />
          <StatTile
            label="À encaisser"
            value={formatCents(stats.to_collect_ttc_cents)}
            sub="TTC"
          />
          <StatTile
            label="En retard"
            value={formatCents(stats.late_ttc_cents)}
            sub={`TTC · ${stats.late_count} facture(s)`}
            tone={stats.late_count ? "danger" : "neutral"}
          />
          <StatTile
            label="Encaissé ce mois-ci"
            value={formatCents(stats.collected_month_cents)}
            sub="TTC"
            tone="ok"
          />
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          role="group"
          aria-label="Filtrer les factures"
          className="flex flex-wrap gap-2"
        >
          {INVOICE_FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              aria-pressed={filter === f.id}
              onClick={() => setFilter(f.id)}
              className={`rounded-full px-3 py-1.5 text-sm font-medium ring-1 ring-inset ${filter === f.id ? "bg-brand-navy text-white ring-brand-navy" : "bg-white text-slate-800 ring-slate-300 hover:bg-slate-50"}`}
            >
              {f.label}
            </button>
          ))}
        </div>
        <Input
          type="search"
          aria-label="Chercher une facture"
          placeholder="Numéro, client, objet…"
          className="max-w-xs"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
        />
      </div>

      {invoices.error && <Alert tone="danger">{invoices.error}</Alert>}
      {!invoices.data ? (
        <Loading />
      ) : invoices.data.items.length === 0 ? (
        <Empty>
          {q.trim()
            ? "Aucune facture ne correspond à cette recherche."
            : filter === "toutes"
              ? "Aucune facture : faites la première depuis « Nouvelle facture », un contrat, un devis accepté ou un chantier."
              : "Aucune facture ici."}
        </Empty>
      ) : (
        <Card
          title={`Mes factures (${invoices.data.items.length})`}
          color="green"
          icon="invoice"
          flush
        >
          <div
            aria-hidden="true"
            className={`hidden gap-x-4 px-5 py-2 md:grid ${GRID} ${tableHead}`}
          >
            <span>Numéro</span>
            <span>Client et objet</span>
            <span>Date</span>
            <span>Échéance</span>
            <span className="text-right">TTC</span>
            <span className="text-right">Reste à payer</span>
            <span>État</span>
          </div>
          <ul>
            {invoices.data.items.map((i) => (
              <li
                key={i.id}
                className={`grid gap-x-4 gap-y-1 px-5 py-3 md:items-center ${GRID} ${tableRow}`}
              >
                <Link
                  href={`/crm/factures/${i.id}`}
                  className="font-semibold text-brand-navy underline"
                >
                  {i.number ?? "Brouillon"}
                </Link>
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold text-slate-900">
                    {i.client_name}
                  </p>
                  <p className="truncate text-sm text-slate-700">{i.title}</p>
                </div>
                <span className="text-sm text-slate-700">
                  {i.issued_on ? formatDate(i.issued_on) : "—"}
                </span>
                <span
                  className={`text-sm ${i.late ? "font-semibold text-red-700" : "text-slate-700"}`}
                >
                  {i.due_on ? formatDate(i.due_on) : "—"}
                </span>
                <span className="text-sm md:text-right">
                  {formatCents(i.total_ttc_cents)}
                </span>
                <span className="text-sm font-semibold md:text-right">
                  {i.remaining_cents ? formatCents(i.remaining_cents) : "—"}
                </span>
                <span>
                  <InvoiceStateBadge invoice={i} />
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <AccountingExport />
    </div>
  );
}

export default function InvoicesPage() {
  return (
    <Suspense fallback={<Loading />}>
      <InvoicesList />
    </Suspense>
  );
}
