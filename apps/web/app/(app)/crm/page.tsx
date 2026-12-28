"use client";

import Link from "next/link";
import { Suspense } from "react";

import { StatTile } from "@/components/blocks";
import { CrmSearch } from "@/components/crm/crm-search";
import { BudgetBar } from "@/components/crm/follow-up";
import { PricesOnly, useSeesPrices } from "@/components/prices-only";
import { Alert, Badge, Card, Loading, PageTitle } from "@/components/ui";
import { percent } from "@/lib/crm";
import { formatCents } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { yearDelta } from "@/lib/stats";
import type { CrmDashboard } from "@/lib/types";

const TODO_LABELS: Record<
  CrmDashboard["todo"][number]["kind"],
  { label: string; tone: "warning" | "danger" | "info" | "ok" }
> = {
  contract_notice: { label: "Préavis", tone: "danger" },
  quote_follow_up: { label: "À relancer", tone: "warning" },
  quote_expiring: { label: "Expire bientôt", tone: "warning" },
  quote_accepted: { label: "Devis signé", tone: "ok" },
  quote_refused: { label: "Devis refusé", tone: "danger" },
  quote_question: { label: "Question du client", tone: "warning" },
  client_request: { label: "Demande d'un client", tone: "ok" },
  won_without_contract: { label: "Marché gagné", tone: "info" },
  visit_not_clocked: { label: "Passage non pointé", tone: "danger" },
  visit_without_agent: { label: "Passage sans agent", tone: "warning" },
  invoice_ready: { label: "Facture prête", tone: "info" },
  invoice_late: { label: "Facture en retard", tone: "danger" },
  project_to_invoice: { label: "À facturer", tone: "warning" },
  stock_to_order: { label: "À commander", tone: "warning" },
  stock_to_count: { label: "À compter", tone: "warning" },
  order_late: { label: "Commande en retard", tone: "danger" },
  missing_without_visit: { label: "Manque", tone: "danger" },
};

const STEP_LINK =
  "flex min-h-24 flex-col justify-center rounded-xl border-2 border-slate-200 bg-white p-4 hover:border-brand-navy focus-visible:outline-2 focus-visible:outline-brand-navy";

/** The first three steps of a company that has nothing in its CRM yet. */
function FirstSteps() {
  return (
    <Card title="Pour commencer" color="green">
      <p className="mb-4 text-sm text-slate-700">
        Votre CRM est vide. Pour démarrer :
      </p>
      <div className="grid gap-3 @2xl/page:grid-cols-3">
        <Link href="/crm/clients?nouveau=1" className={STEP_LINK}>
          <span className="font-semibold text-brand-navy">
            Ajouter un client
          </span>
          <span className="text-sm text-slate-600">
            Son SIRET ou son nom suffit : Pilao trouve l&apos;adresse.
          </span>
        </Link>
        <Link href="/crm/clients?importer=1" className={STEP_LINK}>
          <span className="font-semibold text-brand-navy">
            Importer mes clients
          </span>
          <span className="text-sm text-slate-600">
            Votre liste en Excel ou en CSV, d&apos;un coup.
          </span>
        </Link>
        <PricesOnly>
          <Link href="/crm/devis/nouveau" className={STEP_LINK}>
            <span className="font-semibold text-brand-navy">
              Faire un devis
            </span>
            <span className="text-sm text-slate-600">
              Un devis forfaitaire en Word et en PDF, prêt à envoyer.
            </span>
          </Link>
        </PricesOnly>
      </div>
    </Card>
  );
}

export default function CrmDashboardPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Dashboard />
    </Suspense>
  );
}

/** Eight amounts, for an account that sees the prices (ADR-066). */
function MoneyTiles({ cards }: { cards: CrmDashboard["cards"] }) {
  return (
    <>
      <div className="grid grid-cols-2 gap-2 @2xl/page:grid-cols-4 @2xl/page:gap-3">
        <StatTile
          label="Devis en attente"
          value={formatCents(cards.pending_ht_cents)}
          sub={`${cards.pending_count} devis envoyé(s)`}
        />
        <StatTile
          label="Signé ce mois"
          value={formatCents(cards.accepted_month_ht_cents)}
          sub="devis acceptés, HT"
          tone="ok"
        />
        <StatTile
          label="Contrats actifs"
          value={formatCents(cards.active_yearly_cents)}
          sub={`${cards.active_contracts} contrat(s), HT par an`}
        />
        <StatTile
          label="Taux de réussite"
          value={percent(cards.success_rate_bp)}
          sub="devis, sur 12 mois"
        />
      </div>

      <div className="grid grid-cols-2 gap-2 @2xl/page:grid-cols-4 @2xl/page:gap-3">
        <StatTile
          label="À facturer"
          value={formatCents(cards.draft_ht_cents)}
          sub="brouillons, HT"
        />
        <StatTile
          label="À encaisser"
          value={formatCents(cards.to_collect_ttc_cents)}
          sub={
            cards.late_ttc_cents
              ? `TTC, dont ${formatCents(cards.late_ttc_cents)} en retard`
              : "TTC, rien en retard"
          }
          tone={cards.late_ttc_cents ? "danger" : "neutral"}
        />
        <StatTile
          label="Encaissé ce mois"
          value={formatCents(cards.collected_month_cents)}
          sub="TTC"
          tone="ok"
        />
        <StatTile
          label="CA de l'année"
          value={formatCents(cards.revenue_year_ht_cents)}
          sub={yearDelta(
            cards.revenue_year_ht_cents,
            cards.revenue_last_year_same_day_ht_cents,
          )}
        />
      </div>
    </>
  );
}

function Dashboard() {
  const seesPrices = useSeesPrices();
  const dashboard = useApi<CrmDashboard>("/crm/dashboard");
  if (dashboard.error && !dashboard.data)
    return <Alert tone="danger">{dashboard.error}</Alert>;
  const d = dashboard.data;
  if (!d) return <Loading />;
  const { cards } = d;

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <PageTitle
        title="CRM"
        intro={
          seesPrices
            ? "Vos clients, vos devis, vos contrats et vos factures, et ce qu'il faut faire aujourd'hui."
            : "Vos clients, vos contrats, vos chantiers, et ce qu'il faut faire aujourd'hui."
        }
        icon="clients"
        color="green"
      />
      <CrmSearch />
      {seesPrices && <MoneyTiles cards={cards} />}

      {d.empty && <FirstSteps />}

      <Card title="Aujourd'hui" color="green" icon="planning">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-slate-800">
            {cards.today_count === 0 ? (
              "Aucun passage aujourd'hui."
            ) : (
              <>
                <strong>{cards.today_count}</strong> passage(s)
                aujourd&apos;hui, dont <strong>{cards.today_done}</strong>{" "}
                fait(s).
              </>
            )}
          </p>
          <Link
            href="/crm/planning"
            className="text-sm font-semibold text-brand-navy underline"
          >
            Ouvrir le planning
          </Link>
        </div>
      </Card>

      {d.projects.length > 0 && (
        <Card title="Chantiers en cours" color="green" icon="planning">
          <ul className="space-y-4">
            {d.projects.map((p) => (
              <li key={p.id} className="space-y-1">
                <Link
                  href={`/crm/chantiers/${p.id}`}
                  className="font-semibold text-brand-navy underline"
                >
                  {p.title}
                </Link>{" "}
                <span className="text-sm text-slate-600">{p.client_name}</span>
                {!seesPrices ? null : p.budget_bp != null &&
                  p.cost_cents != null &&
                  p.planned_cost_cents != null ? (
                  <BudgetBar
                    bp={p.budget_bp}
                    cost={p.cost_cents}
                    planned={p.planned_cost_cents}
                  />
                ) : (
                  <p className="text-sm text-slate-600">
                    {p.cost_cents == null
                      ? "Coût réel à compléter (taux des agents, coût des produits)."
                      : `Coût réel ${formatCents(p.cost_cents)} — pas de budget prévu au devis.`}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card title="À traiter" color="amber">
        {d.todo.length === 0 ? (
          <p className="text-sm text-slate-700">
            {seesPrices
              ? "Rien à traiter aujourd'hui : pas de devis à relancer, pas de préavis proche, tous les passages sont pointés et ont un agent, aucune facture en attente."
              : "Rien à traiter aujourd'hui : pas de préavis proche, tous les passages sont pointés et ont un agent."}
          </p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {d.todo.map((t) => (
              <li key={`${t.kind}-${t.id}`}>
                <Link
                  href={t.href}
                  className="flex min-h-11 flex-wrap items-center gap-x-3 gap-y-1 py-2 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-brand-navy"
                >
                  <Badge tone={TODO_LABELS[t.kind].tone}>
                    {TODO_LABELS[t.kind].label}
                  </Badge>
                  <span className="font-semibold text-brand-navy">
                    {t.title}
                  </span>
                  <span className="text-sm text-slate-600">{t.detail}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
