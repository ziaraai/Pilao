"use client";

import Link from "next/link";
import { Suspense } from "react";

import { StatTile } from "@/components/blocks";
import { FlagBadges, StageBadge } from "@/components/crm/quote-stage";
import {
  ListFilterBar,
  NothingFound,
  useListFilters,
} from "@/components/crm/list-filters";
import { QuoteMenu } from "@/components/crm/quote-menu";
import {
  ListHead,
  ListRow,
  RowOwn,
  RowCell,
  RowTitle,
} from "@/components/list-row";
import { useNotice } from "@/components/notice";
import { Alert, buttonClass, Card, Loading, PageTitle } from "@/components/ui";
import { QUOTE_FILTERS, marginText, percent, quotesPath } from "@/lib/crm";
import { formatCents, formatDay } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { CrmQuote, CrmQuotes, QuoteImport } from "@/lib/types";

const GRID =
  "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[10rem_minmax(0,1fr)_7.5rem_6.5rem_6rem_8rem_2.5rem]";

/** The amount of a quote: its total, else « prix unitaires » (a price file without totals). */
function amount(q: CrmQuote): string {
  return q.total_ht_cents == null
    ? "Prix unitaires"
    : formatCents(q.total_ht_cents);
}

export default function QuotesPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Quotes />
    </Suspense>
  );
}

function Quotes() {
  const [filters, setFilters] = useListFilters(QUOTE_FILTERS, "en-cours");
  const [notify, notice] = useNotice();
  const quotes = useApi<CrmQuotes>(
    quotesPath(filters),
    (d) => d.items.some((q) => q.status === "drafting"), // its PDF, on its way
  );
  const waiting = useApi<QuoteImport[]>("/crm/quote-imports");
  const toCheck = waiting.data?.length ?? 0;
  const stats = quotes.data?.stats;

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <PageTitle
        title="Devis"
        intro="Vos devis, où ils en sont, et ce qu'ils vous rapportent."
        icon="quotes"
        color="green"
        actions={
          <div className="flex flex-wrap gap-2">
            <Link
              href="/crm/devis/importer"
              className={buttonClass("secondary")}
            >
              Importer un devis
            </Link>
            <Link href="/crm/devis/nouveau" className={buttonClass()}>
              Nouveau devis
            </Link>
          </div>
        }
      />
      {toCheck > 0 && (
        <Alert tone="warning">
          {toCheck === 1
            ? "Un devis importé attend votre relecture : "
            : `${toCheck} devis importés attendent votre relecture : `}
          <Link href="/crm/devis/importer" className="font-semibold underline">
            {toCheck === 1 ? "le vérifier" : "les vérifier"}
          </Link>
          .
        </Alert>
      )}
      {stats && (
        <div className="grid grid-cols-2 gap-2 @2xl/page:grid-cols-4 @2xl/page:gap-3">
          <StatTile
            label="En attente de réponse"
            value={formatCents(stats.pending_ht_cents)}
            sub={`${stats.pending_count} devis envoyé(s)`}
          />
          <StatTile
            label="Acceptés cette année"
            value={formatCents(stats.accepted_year_ht_cents)}
            sub="HT"
            tone="ok"
          />
          <StatTile
            label="Taux de réussite"
            value={percent(stats.success_rate_bp)}
            sub="sur 12 mois"
          />
          <StatTile
            label="Marge moyenne"
            value={percent(stats.average_margin_bp)}
            sub="pondérée, sur 12 mois"
          />
        </div>
      )}

      <ListFilterBar
        label="Filtrer les devis"
        options={QUOTE_FILTERS}
        value={filters}
        onChange={setFilters}
        search={{
          label: "Rechercher un devis",
          placeholder: "Numéro, client, objet…",
        }}
        dates="Date du devis"
      />

      {quotes.error && <Alert tone="danger">{quotes.error}</Alert>}
      {!quotes.data ? (
        <Loading />
      ) : quotes.data.items.length === 0 ? (
        <NothingFound
          value={filters}
          all="tous"
          onChange={setFilters}
          nothing="Aucun devis ne correspond à cette recherche."
        >
          {filters.filter === "tous"
            ? "Aucun devis : faites le premier depuis « Nouveau devis », ou importez ceux que vous avez déjà (Excel, PDF, photo)."
            : filters.filter === "en-cours"
              ? "Aucun devis en cours. Faites-en un depuis « Nouveau devis » ou « Importer un devis » ; les devis acceptés et perdus sont dans leurs onglets."
              : "Aucun devis à cette étape."}
        </NothingFound>
      ) : (
        <Card
          title={`Devis (${quotes.data.items.length})`}
          color="green"
          icon="quotes"
          flush
        >
          <ListHead grid={GRID} wide="58rem">
            <span>Numéro</span>
            <span>Client et objet</span>
            <span>Date et validité</span>
            <span className="text-right">Montant HT</span>
            <span className="text-right">Marge</span>
            <span>Étape</span>
          </ListHead>
          <ul>
            {quotes.data.items.map((q) => (
              <ListRow
                key={q.id}
                grid={GRID}
                wide="58rem"
                menu={
                  <QuoteMenu
                    quote={q}
                    onChanged={quotes.reload}
                    onNotice={notify}
                  />
                }
              >
                <RowCell at="title">
                  <RowTitle href={`/crm/devis/${q.id}`}>{q.number}</RowTitle>
                </RowCell>
                <RowCell at="line">
                  <p className="truncate font-semibold text-slate-900">
                    {q.client_name ?? "Client à préciser"}
                  </p>
                  <p className="truncate text-slate-700">
                    {q.title ?? "Devis"}
                  </p>
                  {q.bid_id && (
                    <RowOwn>
                      <Link
                        href={`/dossiers/${q.bid_id}`}
                        className="text-xs text-brand-navy underline"
                      >
                        Consultation
                      </Link>
                    </RowOwn>
                  )}
                </RowCell>
                <RowCell at="fact" none={!q.issued_on}>
                  <p className={q.valid_until ? "hidden @2xl/page:block" : ""}>
                    <span className="@[58rem]/page:hidden">Fait le </span>
                    {formatDay(q.issued_on)}
                  </p>
                  <p className="@2xl/page:text-xs @2xl/page:text-slate-600">
                    <span className="@2xl/page:hidden">valable </span>
                    jusqu&apos;au {formatDay(q.valid_until)}
                  </p>
                </RowCell>
                <RowCell
                  at="figure"
                  right
                  className="text-sm font-semibold text-slate-900"
                >
                  {amount(q)}
                  {q.total_ht_cents != null && (
                    <span className="@[58rem]/page:hidden"> HT</span>
                  )}
                </RowCell>
                <RowCell
                  at="fact"
                  label="Marge"
                  right
                  className={`text-sm text-slate-800 ${q.margin_bp == null ? "hidden @2xl/page:block" : ""}`}
                >
                  {marginText(q.margin_bp, q.costs_missing)}
                </RowCell>
                <RowCell at="state" className="flex flex-wrap gap-1">
                  <StageBadge stage={q.stage} />
                  <FlagBadges quote={q} />
                </RowCell>
              </ListRow>
            ))}
          </ul>
        </Card>
      )}
      {notice}
    </div>
  );
}
