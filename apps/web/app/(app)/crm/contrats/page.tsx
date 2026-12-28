"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense } from "react";

import { StatTile } from "@/components/blocks";
import {
  ContractFlagBadges,
  ContractStatusBadge,
} from "@/components/crm/contract-badges";
import { ContractMenu } from "@/components/crm/contract-menu";
import {
  ListFilterBar,
  NothingFound,
  useListFilters,
} from "@/components/crm/list-filters";
import { ListHead, ListRow, RowTitle } from "@/components/list-row";
import { useNotice } from "@/components/notice";
import { useSeesPrices } from "@/components/prices-only";
import { Alert, Card, Loading, PageTitle } from "@/components/ui";
import { CONTRACT_FILTERS, contractsPath, frequencyText } from "@/lib/crm";
import { formatCents, formatDay } from "@/lib/format";
import { parisToday } from "@/lib/crm-execution";
import { useApi } from "@/lib/hooks";
import type { CrmContracts } from "@/lib/types";

const GRID =
  "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[8rem_minmax(0,1.4fr)_minmax(0,1fr)_7rem_4.5rem_5.5rem_7rem_2.5rem]";
const GRID_WITHOUT_PRICES =
  "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[8rem_minmax(0,1.4fr)_minmax(0,1fr)_4.5rem_5.5rem_7rem_2.5rem]";

export default function ContractsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Contracts />
    </Suspense>
  );
}

function Contracts() {
  const router = useRouter();
  const [notify, notice] = useNotice();
  const seesPrices = useSeesPrices();
  const grid = seesPrices ? GRID : GRID_WITHOUT_PRICES;
  const [filters, setFilters] = useListFilters(CONTRACT_FILTERS, "actifs");
  const contracts = useApi<CrmContracts>(contractsPath(filters));
  const stats = contracts.data?.stats;

  return (
    <div className="space-y-6">
      <PageTitle
        title="Contrats"
        subtitle={
          seesPrices
            ? "Vos contrats d'entretien, leur chiffre d'affaires et leurs échéances."
            : "Vos contrats d'entretien, leur rythme et leurs échéances."
        }
        icon="contracts"
        color="green"
        actions={
          seesPrices && (
            <Link
              href="/crm/contrats/nouveau"
              className="rounded-lg bg-brand-navy px-4 py-2 text-sm font-semibold text-white hover:opacity-90"
            >
              Nouveau contrat
            </Link>
          )
        }
      />
      {stats && (
        <div
          className={`grid grid-cols-1 gap-3 sm:grid-cols-2 ${seesPrices ? "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-5" : "@2xl/page:grid-cols-3"}`}
        >
          <StatTile
            label="Contrats actifs"
            value={String(stats.active_count)}
          />
          {seesPrices && (
            <StatTile
              label="Chiffre d'affaires récurrent"
              value={formatCents(stats.active_yearly_cents)}
              sub="HT par an"
              tone="ok"
            />
          )}
          <StatTile
            label="À renouveler"
            value={String(stats.renewal_soon_count)}
            sub="échéance dans les 90 jours"
            tone={stats.renewal_soon_count > 0 ? "warning" : "neutral"}
          />
          <StatTile
            label="Passages du mois"
            value={`${stats.visits_month_done} / ${stats.visits_month_planned}`}
            sub="faits / prévus"
          />
          {seesPrices && (
            <Link href="/crm/factures?filtre=en-retard" className="contents">
              <StatTile
                label="Factures en retard"
                value={String(stats.late_count)}
                sub={stats.late_count ? "à relancer" : "aucune"}
                tone={stats.late_count > 0 ? "danger" : "neutral"}
              />
            </Link>
          )}
        </div>
      )}

      <ListFilterBar
        label="Filtrer les contrats"
        options={CONTRACT_FILTERS}
        value={filters}
        onChange={setFilters}
        search={{
          label: "Rechercher un contrat",
          placeholder: "Numéro, client, objet, adresse…",
        }}
      />

      {contracts.error && <Alert tone="danger">{contracts.error}</Alert>}
      {!contracts.data ? (
        <Loading />
      ) : contracts.data.items.length === 0 ? (
        <NothingFound
          value={filters}
          all="tous"
          onChange={setFilters}
          nothing="Aucun contrat ne correspond à cette recherche."
        >
          {filters.filter === "actifs" || filters.filter === "tous"
            ? seesPrices
              ? "Aucun contrat : créez-le depuis « Nouveau contrat », un devis accepté ou un marché gagné."
              : "Aucun contrat."
            : "Aucun contrat dans cet état."}
        </NothingFound>
      ) : (
        <Card
          title={`Contrats (${contracts.data.items.length})`}
          color="green"
          icon="contracts"
          flush
        >
          <ListHead grid={grid} wide="58rem">
            <span>Numéro</span>
            <span>Client et prestation</span>
            <span>Adresse · fréquence</span>
            {seesPrices && <span className="text-right">Prix par an HT</span>}
            <span className="text-right">
              Passages {parisToday().slice(0, 4)}
            </span>
            <span>Échéance</span>
            <span>État</span>
          </ListHead>
          <ul>
            {contracts.data.items.map((c) => (
              <ListRow
                key={c.id}
                grid={grid}
                wide="58rem"
                menu={
                  seesPrices && (
                    <ContractMenu
                      contract={c}
                      onEdit={() =>
                        router.push(`/crm/contrats/${c.id}?modifier=1`)
                      }
                      onDeleted={() => {
                        contracts.reload();
                        notify({
                          text: `Le contrat ${c.number} est supprimé.`,
                        });
                      }}
                      onChanged={contracts.reload}
                      onNotice={notify}
                    />
                  )
                }
              >
                <RowTitle href={`/crm/contrats/${c.id}`}>{c.number}</RowTitle>
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold text-slate-900">
                    {c.client_name}
                  </p>
                  <p className="truncate text-sm text-slate-700">{c.title}</p>
                </div>
                <div className="min-w-0 text-sm text-slate-800">
                  <p className="truncate">
                    {c.site_name ?? "Adresse du client"}
                  </p>
                  <p className="truncate text-slate-600">
                    {frequencyText(
                      c.frequency_count,
                      c.frequency_period,
                      c.frequency_note,
                    )}
                  </p>
                </div>
                {seesPrices && (
                  <p className="text-sm font-semibold text-slate-900 @[58rem]/page:text-right">
                    {formatCents(c.annual_price_cents)}
                  </p>
                )}
                <p
                  className="text-sm tabular-nums text-slate-800 @[58rem]/page:text-right"
                  title="Passages faits / prévus cette année"
                >
                  <span className="@[58rem]/page:hidden">
                    Passages de l&apos;année :{" "}
                  </span>
                  {c.visits_year_done} / {c.visits_year_planned}
                </p>
                <p className="text-sm text-slate-800">
                  <span className="@[58rem]/page:hidden">Échéance : </span>
                  {formatDay(c.term_end)}
                </p>
                <div className="flex flex-wrap gap-1">
                  <ContractStatusBadge status={c.status} />
                  <ContractFlagBadges flags={c.flags} />
                </div>
              </ListRow>
            ))}
          </ul>
        </Card>
      )}
      {notice}
    </div>
  );
}
