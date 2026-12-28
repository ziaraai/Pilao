"use client";

import Link from "next/link";
import { Suspense, useState } from "react";

import { StatTile } from "@/components/blocks";
import { InvoiceStateBadge } from "@/components/crm/invoice-actions";
import { InvoiceMenu } from "@/components/crm/invoice-menu";
import {
  ListFilterBar,
  NothingFound,
  useListFilters,
} from "@/components/crm/list-filters";
import { ListHead, ListRow, RowCell, RowTitle } from "@/components/list-row";
import { useNotice } from "@/components/notice";
import { Alert, Card, Field, Input, Loading, PageTitle } from "@/components/ui";
import { API_URL } from "@/lib/api";
import { parisToday } from "@/lib/crm-execution";
import { formatCents, formatDay } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { INVOICE_FILTERS, invoicesPath } from "@/lib/invoices";
import type { Invoices } from "@/lib/types";

const GRID =
  "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[8rem_minmax(0,1fr)_8.5rem_7rem_7rem_7.5rem_2.5rem]";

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
  const [filters, setFilters] = useListFilters(INVOICE_FILTERS, "en-cours");
  const [notify, notice] = useNotice();
  const path = invoicesPath(filters);
  const invoices = useApi<Invoices>(
    path,
    (d) => d.items.some((i) => i.file_status === "making"), // its PDF, on its way
  );
  const stats = invoices.data?.stats;

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <PageTitle
        title="Factures"
        intro="Ce qui reste à facturer, à encaisser, et ce qui est en retard."
        icon="invoice"
        color="green"
        actions={
          <div className="flex flex-wrap gap-2">
            <a
              href={`${API_URL}${path.replace("/crm/invoices?", "/crm/invoices/export.xlsx?")}`}
              title="Un Excel des factures affichées : l'onglet choisi et la recherche"
              className="rounded-lg bg-white px-4 py-2 text-sm font-semibold text-brand-navy ring-1 ring-inset ring-slate-400 hover:bg-slate-50"
            >
              Exporter la liste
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
        <div className="grid grid-cols-2 gap-2 @2xl/page:grid-cols-4 @2xl/page:gap-3">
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

      <ListFilterBar
        label="Filtrer les factures"
        options={INVOICE_FILTERS}
        value={filters}
        onChange={setFilters}
        search={{
          label: "Rechercher une facture",
          placeholder: "Numéro, client, objet…",
        }}
        dates="Date de la facture"
      />

      {invoices.error && <Alert tone="danger">{invoices.error}</Alert>}
      {!invoices.data ? (
        <Loading />
      ) : invoices.data.items.length === 0 ? (
        <NothingFound
          value={filters}
          all="toutes"
          onChange={setFilters}
          nothing="Aucune facture ne correspond à cette recherche."
        >
          {filters.filter === "toutes"
            ? "Aucune facture : faites la première depuis « Nouvelle facture », un contrat, un devis accepté ou un chantier."
            : filters.filter === "en-cours"
              ? "Rien à émettre ni à encaisser. Les factures payées et annulées sont dans « Toutes »."
              : "Aucune facture ici."}
        </NothingFound>
      ) : (
        <Card
          title={`Factures (${invoices.data.items.length})`}
          color="green"
          icon="invoice"
          flush
        >
          <ListHead grid={GRID} wide="58rem">
            <span>Numéro</span>
            <span>Client et objet</span>
            <span>Date et échéance</span>
            <span className="text-right">TTC</span>
            <span className="text-right">Reste à payer</span>
            <span>État</span>
          </ListHead>
          <ul>
            {invoices.data.items.map((i) => {
              // on a phone: when it is due while money is owed, else when it was made
              const owed = !!i.remaining_cents && !!i.due_on;
              return (
                <ListRow
                  key={i.id}
                  grid={GRID}
                  wide="58rem"
                  menu={
                    <InvoiceMenu
                      invoice={i}
                      onChanged={invoices.reload}
                      onNotice={notify}
                    />
                  }
                >
                  <RowCell at="title">
                    <RowTitle href={`/crm/factures/${i.id}`}>
                      {i.number ?? "Brouillon"}
                    </RowTitle>
                  </RowCell>
                  <RowCell at="line">
                    <p className="truncate font-semibold text-slate-900">
                      {i.client_name}
                    </p>
                    <p className="truncate text-slate-700">{i.title}</p>
                  </RowCell>
                  <RowCell at="fact" none={!i.issued_on}>
                    <p className={owed ? "hidden @2xl/page:block" : ""}>
                      <span className="@[58rem]/page:hidden">Faite le </span>
                      {formatDay(i.issued_on)}
                    </p>
                    {i.due_on && (
                      <p
                        className={`@2xl/page:text-xs ${owed ? "" : "hidden @2xl/page:block"} ${i.late ? "font-semibold text-red-700" : "@2xl/page:text-slate-600"}`}
                      >
                        échéance {formatDay(i.due_on)}
                      </p>
                    )}
                  </RowCell>
                  <RowCell at="figure" label="TTC" right>
                    {formatCents(i.total_ttc_cents)}
                  </RowCell>
                  <RowCell
                    at="fact"
                    label="Reste à payer"
                    right
                    none={!i.remaining_cents}
                    className={`text-sm font-semibold text-slate-900 ${i.remaining_cents === i.total_ttc_cents ? "hidden @2xl/page:block" : ""}`}
                  >
                    {formatCents(i.remaining_cents)}
                  </RowCell>
                  <RowCell at="state">
                    <InvoiceStateBadge invoice={i} />
                  </RowCell>
                </ListRow>
              );
            })}
          </ul>
        </Card>
      )}
      <AccountingExport />
      {notice}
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
