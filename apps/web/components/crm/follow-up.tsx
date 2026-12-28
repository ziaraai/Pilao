"use client";

import Link from "next/link";

import { StatTile } from "@/components/blocks";
import { useSeesPrices } from "@/components/prices-only";
import { Alert, Card, Loading } from "@/components/ui";
import { percent } from "@/lib/crm";
import { durationText } from "@/lib/crm-execution";
import { formatCents, formatDate } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { budgetBarWidth, budgetText, budgetTone } from "@/lib/invoices";
import type { ContractFollowUp, ProjectFigures } from "@/lib/types";

/** Shown when a cost is missing: the margin is never guessed. */
function CostsMissing() {
  return (
    <Alert tone="warning">
      Coûts à compléter : le coût horaire d&apos;un agent (
      <Link href="/crm/equipe" className="underline">
        Équipe
      </Link>
      ) ou le coût chargé de l&apos;entreprise (
      <Link href="/profil?onglet=chiffre-affaires" className="underline">
        Profil › Chiffre d&apos;affaires
      </Link>
      ), ou le coût d&apos;un produit (
      <Link href="/crm/stock" className="underline">
        Stock
      </Link>
      ). La marge réelle s&apos;affiche une fois ces coûts saisis.
    </Alert>
  );
}

function marginTone(
  bp: number | null,
): "neutral" | "ok" | "warning" | "danger" {
  if (bp === null) return "neutral";
  if (bp < 0) return "danger";
  if (bp < 1000) return "warning";
  return "ok";
}

/** « Suivi » of a contract: hours planned and clocked, real cost and margin (for the company
 * only, never on a document or the agent's page). */
export function ContractFollowUpCard({ contractId }: { contractId: string }) {
  const seesPrices = useSeesPrices();
  const f = useApi<ContractFollowUp>(`/crm/contracts/${contractId}/follow-up`);
  const d = f.data;
  return (
    <Card title="Suivi" color="green" icon="results">
      {f.error && <Alert tone="danger">{f.error}</Alert>}
      {!d ? (
        <Loading />
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 sm:gap-3">
            <StatTile
              label="Heures prévues par mois"
              value={durationText(d.planned_minutes_per_month)}
              sub="Selon le rythme"
            />
            <StatTile
              label="Pointé ce mois-ci"
              value={durationText(d.worked_minutes_month)}
            />
            <StatTile
              label="Pointé sur la période"
              value={durationText(d.worked_minutes_12m)}
              sub={
                d.period_days > 0
                  ? `Du ${formatDate(d.period_start)} à hier`
                  : "La période commence aujourd'hui"
              }
            />
          </div>
          {seesPrices && (
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 sm:gap-3">
              <StatTile
                label="Prix de la période HT"
                value={formatCents(d.revenue_cents)}
                sub="Prix par an au prorata des jours"
              />
              <StatTile
                label="Coût réel"
                value={
                  d.cost_cents === null
                    ? "À compléter"
                    : formatCents(d.cost_cents)
                }
                sub="Heures pointées et produits"
              />
              <StatTile
                label="Marge réelle (pour vous seulement)"
                value={percent(d.margin_bp)}
                tone={marginTone(d.margin_bp)}
                sub={
                  d.quote_margin_bp !== null
                    ? `Prévue au devis : ${percent(d.quote_margin_bp)}`
                    : d.worked_minutes_12m === 0
                      ? "Rien de pointé sur la période"
                      : undefined
                }
              />
            </div>
          )}
          {d.bid_hours && (
            <p className="text-sm text-slate-700">
              Heures du chiffrage du marché : <strong>{d.bid_hours}</strong>.
            </p>
          )}
          {seesPrices && d.costs_missing && <CostsMissing />}
        </div>
      )}
    </Card>
  );
}

/** The figures of a one-off work: hours sold and clocked, real cost, margin. */
export function ProjectFiguresCard({ projectId }: { projectId: string }) {
  const seesPrices = useSeesPrices();
  const f = useApi<ProjectFigures>(`/crm/projects/${projectId}/figures`);
  const d = f.data;
  return (
    <Card
      title={seesPrices ? "Chiffres" : "Heures"}
      color="green"
      icon="results"
    >
      {f.error && <Alert tone="danger">{f.error}</Alert>}
      {!d ? (
        <Loading />
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2 @2xl/page:grid-cols-4 @2xl/page:gap-3">
            <StatTile
              label="Heures vendues"
              value={
                d.sold_minutes === null ? "—" : durationText(d.sold_minutes)
              }
              sub={
                d.sold_minutes === null ? "Pas de devis en heures" : "Au devis"
              }
            />
            <StatTile
              label="Heures pointées"
              value={durationText(d.worked_minutes)}
              tone={
                d.sold_minutes !== null && d.worked_minutes > d.sold_minutes
                  ? "warning"
                  : "neutral"
              }
            />
            {seesPrices && (
              <>
                <StatTile
                  label="Coût réel"
                  value={
                    d.cost_cents === null
                      ? "À compléter"
                      : formatCents(d.cost_cents)
                  }
                  sub={
                    d.purchases_cents > 0
                      ? `dont achats : ${formatCents(d.purchases_cents)}`
                      : undefined
                  }
                />
                <StatTile
                  label="Marge réelle (pour vous seulement)"
                  value={percent(d.margin_bp)}
                  tone={marginTone(d.margin_bp)}
                  sub={
                    d.amount_ht_cents === null
                      ? "Sans devis : pas de marge"
                      : d.worked_minutes === 0
                        ? "Rien de pointé pour l'instant"
                        : `Sur ${formatCents(d.amount_ht_cents)} HT`
                  }
                />
              </>
            )}
          </div>
          {d.budget_bp != null &&
            d.cost_cents != null &&
            d.planned_cost_cents != null && (
              <BudgetBar
                bp={d.budget_bp}
                cost={d.cost_cents}
                planned={d.planned_cost_cents}
              />
            )}
          {seesPrices && d.costs_missing && <CostsMissing />}
        </div>
      )}
    </Card>
  );
}

const BAR_TONE = {
  green: "bg-emerald-500",
  amber: "bg-amber-500",
  red: "bg-red-600",
  slate: "bg-slate-400",
} as const;

/** « Budget consommé »: the real cost against the cost the quote planned. */
export function BudgetBar({
  bp,
  cost,
  planned,
}: {
  bp: number;
  cost: number;
  planned: number;
}) {
  const tone = budgetTone(bp);
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap justify-between gap-2 text-sm">
        <span className="font-semibold text-slate-900">
          Budget consommé : {percent(bp)}
        </span>
        <span className="text-slate-700">{budgetText(cost, planned)}</span>
      </div>
      <div
        role="progressbar"
        aria-label="Budget consommé"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={budgetBarWidth(bp)}
        className="h-3 overflow-hidden rounded-full bg-slate-200"
      >
        <div
          className={`h-full ${BAR_TONE[tone]}`}
          style={{ width: `${budgetBarWidth(bp)}%` }}
        />
      </div>
    </div>
  );
}
