"use client";

import Link from "next/link";
import { Fragment, useState } from "react";

import { useSeesPrices } from "@/components/prices-only";
import {
  Alert,
  Badge,
  Button,
  Card,
  Empty,
  Loading,
  tableHead,
} from "@/components/ui";
import { API_URL } from "@/lib/api";
import {
  clockText,
  dayText,
  durationText,
  monthOf,
  parisToday,
  shiftMonth,
} from "@/lib/crm-execution";
import { formatCents } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Payroll } from "@/lib/types";

const GRID =
  "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[minmax(0,1fr)_6rem_6rem_6rem_6rem_4rem_7rem_6rem]";
const GRID_WITHOUT_PRICES =
  "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[minmax(0,1fr)_6rem_6rem_6rem_6rem_4rem_6rem]";

function monthTitle(month: string): string {
  const text = new Intl.DateTimeFormat("fr-FR", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(`${month}-01T00:00:00Z`));
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** « Heures »: the hours of each agent in a month (night, Sunday, holidays), the days, the
 * cost; a click shows the visits; « Exporter pour la paie » gives the Excel file. */
export function PayrollPanel() {
  const seesPrices = useSeesPrices();
  const grid = seesPrices ? GRID : GRID_WITHOUT_PRICES;
  const [month, setMonth] = useState(monthOf(parisToday()));
  const [open, setOpen] = useState<string | null>(null);
  const payroll = useApi<Payroll>(`/crm/payroll?month=${month}`);
  const p = payroll.data?.month === month ? payroll.data : undefined;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            onClick={() => setMonth(shiftMonth(month, -1))}
          >
            ← Mois précédent
          </Button>
          <span className="px-2 text-base font-semibold text-slate-900">
            {monthTitle(month)}
          </span>
          <Button
            variant="secondary"
            disabled={month >= monthOf(parisToday())}
            onClick={() => setMonth(shiftMonth(month, 1))}
          >
            Mois suivant →
          </Button>
        </div>
        <a
          href={`${API_URL}/crm/payroll.xlsx?month=${month}`}
          className="rounded-lg bg-brand-navy px-4 py-2 text-sm font-semibold text-white hover:opacity-90"
        >
          Exporter pour la paie
        </a>
      </div>
      <p className="text-sm text-slate-600">
        Nuit : 21 h – 6 h. Pilao ne calcule ni salaire ni majoration.
      </p>
      {payroll.error && <Alert tone="danger">{payroll.error}</Alert>}
      {!p ? (
        <Loading />
      ) : p.agents.length === 0 ? (
        <Empty>Aucune heure pointée ce mois-ci.</Empty>
      ) : (
        <Card title="Heures du mois" color="green" icon="team" flush>
          <div
            aria-hidden="true"
            className={`hidden gap-x-3 px-5 py-2 @[58rem]/page:grid ${grid} ${tableHead}`}
          >
            <span>Agent</span>
            <span className="text-right">Heures</span>
            <span className="text-right">dont nuit</span>
            <span className="text-right">dont dimanche</span>
            <span className="text-right">dont fériés</span>
            <span className="text-right">Jours</span>
            {seesPrices && <span className="text-right">Coût</span>}
            <span>À corriger</span>
          </div>
          <ul>
            {p.agents.map((a) => (
              <Fragment key={a.agent_id}>
                <li className="border-t border-slate-200">
                  <button
                    type="button"
                    aria-expanded={open === a.agent_id}
                    onClick={() =>
                      setOpen(open === a.agent_id ? null : a.agent_id)
                    }
                    className={`grid w-full gap-x-3 gap-y-1 px-5 py-3 text-left text-sm hover:bg-slate-50 @[58rem]/page:items-center ${grid}`}
                  >
                    <span className="font-semibold text-brand-navy underline">
                      {a.name}
                    </span>
                    <span className="tabular-nums @[58rem]/page:text-right">
                      <span className="@[58rem]/page:hidden">Heures : </span>
                      {durationText(a.minutes)}
                    </span>
                    <span className="tabular-nums @[58rem]/page:text-right">
                      <span className="@[58rem]/page:hidden">Nuit : </span>
                      {a.night_minutes ? durationText(a.night_minutes) : "—"}
                    </span>
                    <span className="tabular-nums @[58rem]/page:text-right">
                      <span className="@[58rem]/page:hidden">Dimanche : </span>
                      {a.sunday_minutes ? durationText(a.sunday_minutes) : "—"}
                    </span>
                    <span className="tabular-nums @[58rem]/page:text-right">
                      <span className="@[58rem]/page:hidden">Fériés : </span>
                      {a.holiday_minutes
                        ? durationText(a.holiday_minutes)
                        : "—"}
                    </span>
                    <span className="tabular-nums @[58rem]/page:text-right">
                      <span className="@[58rem]/page:hidden">Jours : </span>
                      {a.days}
                    </span>
                    {seesPrices && (
                      <span className="tabular-nums @[58rem]/page:text-right">
                        <span className="@[58rem]/page:hidden">Coût : </span>
                        {a.cost_cents == null
                          ? "Taux à compléter"
                          : formatCents(a.cost_cents)}
                      </span>
                    )}
                    <span>
                      {a.to_fix > 0 ? (
                        <Badge tone="warning">{a.to_fix} à corriger</Badge>
                      ) : (
                        "—"
                      )}
                    </span>
                  </button>
                </li>
                {open === a.agent_id && (
                  <li className="bg-slate-50 px-5 py-3">
                    <ul className="space-y-1 text-sm">
                      {a.lines.map((l) => (
                        <li
                          key={`${l.visit_id}-${l.arrived_at}`}
                          className={`flex flex-wrap items-center gap-x-3 gap-y-1 rounded px-2 py-1 ${l.to_fix ? "bg-amber-50 ring-1 ring-inset ring-amber-300" : ""}`}
                        >
                          <span className="font-semibold">
                            {dayText(l.day)}
                          </span>
                          <span>
                            {clockText(l.arrived_at)} →{" "}
                            {l.left_at ? clockText(l.left_at) : "pas de départ"}
                          </span>
                          <span className="tabular-nums">
                            {l.to_fix ? "—" : durationText(l.minutes)}
                          </span>
                          <span className="text-slate-700">
                            {l.client_name} — {l.title}
                          </span>
                          {l.corrected && <Badge tone="info">Corrigé</Badge>}
                          {l.to_fix && (
                            <Link
                              href={`/crm/planning?passage=${l.visit_id}`}
                              className="font-semibold text-amber-900 underline"
                            >
                              À corriger : ouvrir le passage
                            </Link>
                          )}
                        </li>
                      ))}
                    </ul>
                  </li>
                )}
              </Fragment>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
