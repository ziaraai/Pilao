"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { StatTile } from "@/components/blocks";
import {
  Alert,
  Card,
  Empty,
  Loading,
  PageTitle,
  Select,
} from "@/components/ui";
import { API_URL } from "@/lib/api";
import { percent } from "@/lib/crm";
import { durationText, parisToday } from "@/lib/crm-execution";
import { formatCents } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { axisLabel, daysText, niceTicks, sortRows } from "@/lib/stats";
import type { Stats } from "@/lib/types";

/* The first three categorical slots of the validated chart palette (light surface): they
 * stay apart for colour-blind readers; two sit under 3:1 against white, so every value
 * is also in the table « Voir les chiffres » and in the tooltip. */
const SERIES = [
  { key: "contracts_cents", label: "Contrats", colour: "#257de0" },
  { key: "quotes_cents", label: "Devis et chantiers", colour: "#f47230" },
  { key: "free_cents", label: "Factures libres", colour: "#00b894" },
] as const;

const MONTHS = [
  "janv.",
  "févr.",
  "mars",
  "avr.",
  "mai",
  "juin",
  "juil.",
  "août",
  "sept.",
  "oct.",
  "nov.",
  "déc.",
];
const MONTH_NAMES = [
  "Janvier",
  "Février",
  "Mars",
  "Avril",
  "Mai",
  "Juin",
  "Juillet",
  "Août",
  "Septembre",
  "Octobre",
  "Novembre",
  "Décembre",
];

const PLOT_HEIGHT = 200;

function Legend() {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-slate-700">
      {SERIES.map((s) => (
        <li key={s.key} className="flex items-center gap-2">
          <span
            aria-hidden="true"
            className="inline-block h-3 w-3 rounded-sm"
            style={{ background: s.colour }}
          />
          {s.label}
        </li>
      ))}
    </ul>
  );
}

/** « CA par mois »: stacked columns (contracts at the base), one axis in euros HT, a
 * tooltip per month, the figures in a table underneath. */
function MonthlyChart({ months }: { months: Stats["months"] }) {
  const [hover, setHover] = useState<number | null>(null);
  const rows = months.map((m) => ({
    ...m,
    total: m.contracts_cents + m.quotes_cents + m.free_cents,
  }));
  const max = Math.max(
    0,
    ...rows.map((r) =>
      SERIES.reduce((sum, s) => sum + Math.max(0, r[s.key]), 0),
    ),
  );
  const ticks = niceTicks(max);
  const top = ticks[ticks.length - 1] || 1;
  const px = (cents: number) => (Math.max(0, cents) / top) * PLOT_HEIGHT;

  return (
    <div className="space-y-3">
      <Legend />
      <div className="flex gap-2">
        <div
          aria-hidden="true"
          className="relative w-14 shrink-0 text-right text-xs tabular-nums text-slate-500"
          style={{ height: PLOT_HEIGHT }}
        >
          {ticks.map((t) => (
            <span
              key={t}
              className="absolute right-0 translate-y-1/2"
              style={{ bottom: px(t) }}
            >
              {axisLabel(t)}
            </span>
          ))}
        </div>
        <div className="relative min-w-0 flex-1">
          <div className="relative" style={{ height: PLOT_HEIGHT }}>
            {ticks.map((t) => (
              <div
                key={t}
                aria-hidden="true"
                className="absolute inset-x-0 border-t border-slate-200"
                style={{ bottom: px(t) }}
              />
            ))}
            <div className="absolute inset-0 grid grid-cols-12">
              {rows.map((r, i) => {
                const parts = SERIES.filter((s) => r[s.key] > 0);
                return (
                  <button
                    key={r.month}
                    type="button"
                    aria-label={`${MONTH_NAMES[r.month - 1]} : ${formatCents(r.total)} HT (${SERIES.map((s) => `${s.label} ${formatCents(r[s.key])}`).join(", ")})`}
                    onMouseEnter={() => setHover(i)}
                    onMouseLeave={() => setHover(null)}
                    onFocus={() => setHover(i)}
                    onBlur={() => setHover(null)}
                    className={`relative flex h-full flex-col-reverse items-center rounded-sm outline-offset-2 ${hover === i ? "bg-slate-100/70" : ""}`}
                  >
                    {parts.map((s, j) => (
                      <span
                        key={s.key}
                        aria-hidden="true"
                        className={`block w-full max-w-6 ${j === parts.length - 1 ? "rounded-t" : ""} ${j > 0 ? "border-b-2 border-white" : ""}`}
                        style={{
                          height: px(r[s.key]) + (j > 0 ? 2 : 0),
                          background: s.colour,
                          backgroundClip: "padding-box",
                        }}
                      />
                    ))}
                  </button>
                );
              })}
            </div>
            {hover != null && (
              <div
                role="tooltip"
                className="pointer-events-none absolute top-0 z-10 w-56 rounded-md bg-white p-3 text-xs shadow-lg ring-1 ring-slate-300"
                style={
                  hover <= 7
                    ? { left: `${((hover + 1) / 12) * 100}%` }
                    : { right: `${((12 - hover) / 12) * 100}%` }
                }
              >
                <p className="font-semibold text-slate-900">
                  {MONTH_NAMES[rows[hover].month - 1]}
                </p>
                <ul className="mt-1 space-y-0.5">
                  {SERIES.map((s) => (
                    <li
                      key={s.key}
                      className="flex items-center justify-between gap-3 text-slate-700"
                    >
                      <span className="flex items-center gap-1.5">
                        <span
                          aria-hidden="true"
                          className="inline-block h-2.5 w-2.5 rounded-sm"
                          style={{ background: s.colour }}
                        />
                        {s.label}
                      </span>
                      <span className="tabular-nums">
                        {formatCents(rows[hover][s.key])}
                      </span>
                    </li>
                  ))}
                </ul>
                <p className="mt-1 flex justify-between border-t border-slate-200 pt-1 font-semibold text-slate-900">
                  <span>Total HT</span>
                  <span className="tabular-nums">
                    {formatCents(rows[hover].total)}
                  </span>
                </p>
              </div>
            )}
          </div>
          <div
            aria-hidden="true"
            className="mt-1 grid grid-cols-12 text-center text-xs text-slate-500"
          >
            {rows.map((r) => (
              <span key={r.month}>
                <span className="@2xl/page:hidden">
                  {MONTH_NAMES[r.month - 1][0]}
                </span>
                <span className="hidden @2xl/page:inline">
                  {MONTHS[r.month - 1]}
                </span>
              </span>
            ))}
          </div>
        </div>
      </div>
      <details className="text-sm">
        <summary className="cursor-pointer font-semibold text-brand-navy">
          Voir les chiffres
        </summary>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full min-w-[32rem] text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-left text-xs text-slate-600">
                <th className="py-1.5 pr-3 font-semibold">Mois</th>
                {SERIES.map((s) => (
                  <th
                    key={s.key}
                    className="py-1.5 pr-3 text-right font-semibold"
                  >
                    {s.label}
                  </th>
                ))}
                <th className="py-1.5 text-right font-semibold">Total HT</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {rows.map((r) => (
                <tr key={r.month} className="border-b border-slate-100">
                  <td className="py-1.5 pr-3">{MONTH_NAMES[r.month - 1]}</td>
                  {SERIES.map((s) => (
                    <td key={s.key} className="py-1.5 pr-3 text-right">
                      {formatCents(r[s.key])}
                    </td>
                  ))}
                  <td className="py-1.5 text-right font-semibold">
                    {formatCents(r.total)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}

/** « D'où vient l'argent »: the share of each source, then the ten first clients. */
function Sources({ stats }: { stats: Stats }) {
  const total = SERIES.reduce(
    (sum, s) => sum + Math.max(0, stats.sources[s.key]),
    0,
  );
  const best = Math.max(1, ...stats.top_clients.map((c) => c.revenue_ht_cents));
  return (
    <div className="space-y-5">
      {total > 0 && (
        <div className="space-y-2">
          <div
            role="img"
            aria-label={SERIES.map(
              (s) =>
                `${s.label} ${percent(Math.round((Math.max(0, stats.sources[s.key]) / total) * 10000))}`,
            ).join(", ")}
            className="flex h-7 gap-0.5"
          >
            {SERIES.map((s) => {
              const share = Math.max(0, stats.sources[s.key]) / total;
              if (share === 0) return null;
              return (
                <div
                  key={s.key}
                  className="flex items-center overflow-hidden rounded px-2 text-xs font-semibold text-white"
                  style={{ width: `${share * 100}%`, background: s.colour }}
                  title={`${s.label} : ${formatCents(stats.sources[s.key])} HT`}
                >
                  {share >= 0.12 ? `${Math.round(share * 100)} %` : ""}
                </div>
              );
            })}
          </div>
          <ul className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-slate-700">
            {SERIES.map((s) => (
              <li key={s.key} className="flex items-center gap-2">
                <span
                  aria-hidden="true"
                  className="inline-block h-3 w-3 rounded-sm"
                  style={{ background: s.colour }}
                />
                {s.label} : {formatCents(stats.sources[s.key])}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div>
        <h3 className="mb-2 text-sm font-semibold text-slate-900">
          Les 10 premiers clients
        </h3>
        {stats.top_clients.length === 0 ? (
          <p className="text-sm text-slate-600">Aucune facture cette année.</p>
        ) : (
          <ul className="space-y-1.5 text-sm">
            {stats.top_clients.map((c) => (
              <li
                key={c.client_id}
                className="grid grid-cols-[minmax(0,12rem)_1fr] items-center gap-3"
              >
                <Link
                  href={`/crm/clients/${c.client_id}`}
                  className="truncate text-brand-navy underline"
                >
                  {c.name}
                </Link>
                <span className="flex items-center gap-2">
                  <span
                    aria-hidden="true"
                    className="block h-3 rounded-r"
                    style={{
                      width: `${Math.max(1, (Math.max(0, c.revenue_ht_cents) / best) * 70)}%`,
                      background: SERIES[0].colour,
                    }}
                  />
                  <span className="whitespace-nowrap tabular-nums text-slate-800">
                    {formatCents(c.revenue_ht_cents)}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

const cost = (r: Stats["profitability"][number]) =>
  r.cost_cents == null ? "À compléter" : formatCents(r.cost_cents);

type SortKey =
  "label" | "sold_cents" | "invoiced_cents" | "cost_cents" | "margin_bp";

/** « Rentabilité »: each contract and work, sold, invoiced, real cost, margin; any column
 * sorts; a row opens its page. */
function Profitability({ rows }: { rows: Stats["profitability"] }) {
  const [key, setKey] = useState<SortKey>("invoiced_cents");
  const [dir, setDir] = useState<"asc" | "desc">("desc");
  const sorted = sortRows(rows, key, dir);
  /** ``wide``: a column of its own on a computer, said under the name on a phone. */
  const columns: {
    key: SortKey;
    label: string;
    right?: boolean;
    wide?: boolean;
  }[] = [
    { key: "label", label: "Contrat ou chantier" },
    { key: "sold_cents", label: "Vendu HT", right: true, wide: true },
    { key: "invoiced_cents", label: "Facturé HT", right: true },
    { key: "cost_cents", label: "Coût réel", right: true, wide: true },
    { key: "margin_bp", label: "Marge", right: true },
  ];
  if (rows.length === 0)
    return (
      <p className="text-sm text-slate-600">
        Rien à montrer : aucun contrat ni chantier facturé cette année.
      </p>
    );
  return (
    <div>
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-slate-200 text-xs text-slate-600">
            {columns.map((c) => (
              <th
                key={c.key}
                scope="col"
                aria-sort={
                  key === c.key
                    ? dir === "asc"
                      ? "ascending"
                      : "descending"
                    : "none"
                }
                className={`py-1.5 font-semibold ${c.key === "margin_bp" ? "" : "pr-3"} ${c.right ? "text-right" : "text-left"} ${c.wide ? "hidden @2xl/page:table-cell" : ""}`}
              >
                <button
                  type="button"
                  className="hover:text-slate-900"
                  onClick={() => {
                    if (key === c.key) setDir(dir === "asc" ? "desc" : "asc");
                    else {
                      setKey(c.key);
                      setDir(c.key === "label" ? "asc" : "desc");
                    }
                  }}
                >
                  {c.label}
                  {key === c.key ? (dir === "asc" ? " ↑" : " ↓") : ""}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="tabular-nums">
          {sorted.map((r) => (
            <tr key={`${r.kind}-${r.id}`} className="border-b border-slate-100">
              <td className="py-1.5 pr-3">
                <Link href={r.href} className="text-brand-navy underline">
                  {r.label}
                </Link>
                <span className="block text-xs text-slate-600">
                  {r.kind === "contract" ? "Contrat" : "Chantier"} ·{" "}
                  {r.client_name}
                </span>
                <span className="block text-xs text-slate-600 @2xl/page:hidden">
                  Vendu {formatCents(r.sold_cents)} · Coût{" "}
                  {cost(r).toLowerCase()}
                </span>
              </td>
              <td className="hidden @2xl/page:table-cell py-1.5 pr-3 text-right">
                {formatCents(r.sold_cents)}
              </td>
              <td className="py-1.5 pr-3 text-right align-top whitespace-nowrap @2xl/page:align-middle">
                {formatCents(r.invoiced_cents)}
              </td>
              <td className="hidden @2xl/page:table-cell py-1.5 pr-3 text-right">
                {cost(r)}
              </td>
              <td
                className={`py-1.5 text-right align-top font-semibold whitespace-nowrap @2xl/page:align-middle ${r.margin_bp != null && r.margin_bp < 0 ? "text-red-700" : ""}`}
              >
                {percent(r.margin_bp)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function StatsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Statistics />
    </Suspense>
  );
}

function Statistics() {
  const router = useRouter();
  const thisYear = Number(parisToday().slice(0, 4));
  const years = Array.from({ length: 5 }, (_, i) => thisYear - i);
  const asked = Number(useSearchParams().get("annee"));
  const year = years.includes(asked) ? asked : thisYear;
  const stats = useApi<Stats>(`/crm/stats?year=${year}`);
  const s = stats.data?.year === year ? stats.data : undefined;

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <PageTitle
        title="Statistiques"
        intro="Ce que vous facturez, ce que cela vous coûte, et ce qui vous rapporte. Montants HT."
        icon="chart"
        color="green"
        actions={
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-sm">
              <span className="mb-1 block font-medium text-slate-800">
                Année
              </span>
              <Select
                value={year}
                onChange={(e) =>
                  router.replace(`/crm/statistiques?annee=${e.target.value}`, {
                    scroll: false,
                  })
                }
              >
                {years.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </Select>
            </label>
            <a
              href={`${API_URL}/crm/stats.xlsx?year=${year}`}
              className="rounded-lg bg-white px-4 py-2 text-sm font-semibold text-brand-navy ring-1 ring-inset ring-slate-400 hover:bg-slate-50"
            >
              Tout exporter vers Excel
            </a>
          </div>
        }
      />
      {stats.error && <Alert tone="danger">{stats.error}</Alert>}
      {!s ? (
        <Loading />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2 @2xl/page:grid-cols-4 @2xl/page:gap-3">
            <StatTile
              label="CA facturé"
              value={formatCents(s.figures.revenue_ht_cents)}
              sub="HT, avoirs déduits"
            />
            <StatTile
              label="Coût réel"
              value={
                s.figures.cost_cents == null
                  ? "À compléter"
                  : formatCents(s.figures.cost_cents)
              }
              sub={
                s.figures.costs_missing
                  ? "Des coûts manquent (taux, produits)"
                  : "Heures et produits"
              }
              tone={s.figures.costs_missing ? "warning" : "neutral"}
            />
            <StatTile
              label="Marge réelle"
              value={percent(s.figures.margin_bp)}
              sub="pour vous seulement"
              tone={
                s.figures.margin_bp != null && s.figures.margin_bp < 0
                  ? "danger"
                  : "neutral"
              }
            />
            <StatTile
              label="Encaissé"
              value={formatCents(s.figures.collected_cents)}
              sub="TTC"
              tone="ok"
            />
          </div>

          <Card title={`CA par mois — ${s.year}`} color="green" icon="chart">
            {s.figures.revenue_ht_cents === 0 &&
            s.months.every(
              (m) => !m.contracts_cents && !m.quotes_cents && !m.free_cents,
            ) ? (
              <Empty>Aucune facture émise en {s.year}.</Empty>
            ) : (
              <MonthlyChart months={s.months} />
            )}
          </Card>

          <div className="grid gap-6 @[45rem]/page:grid-cols-2">
            <Card title="D'où vient l'argent" color="green">
              <Sources stats={s} />
            </Card>
            <Card title="Heures par agent" color="green" icon="team">
              {s.agents.length === 0 ? (
                <p className="text-sm text-slate-600">
                  Aucune heure pointée cette année.
                </p>
              ) : (
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 text-left text-xs text-slate-600">
                      <th className="py-1.5 pr-3 font-semibold">Agent</th>
                      <th className="py-1.5 pr-3 text-right font-semibold">
                        Heures
                      </th>
                      <th className="py-1.5 pr-3 text-right font-semibold">
                        Jours
                      </th>
                      <th className="py-1.5 text-right font-semibold">Coût</th>
                    </tr>
                  </thead>
                  <tbody className="tabular-nums">
                    {s.agents.map((a) => (
                      <tr
                        key={a.agent_id}
                        className="border-b border-slate-100"
                      >
                        <td className="py-1.5 pr-3">{a.name}</td>
                        <td className="py-1.5 pr-3 text-right">
                          {durationText(a.minutes)}
                        </td>
                        <td className="py-1.5 pr-3 text-right">{a.days}</td>
                        <td className="py-1.5 text-right">
                          {a.cost_cents == null
                            ? "Taux à compléter"
                            : formatCents(a.cost_cents)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </div>

          <Card title="Rentabilité" color="green">
            <Profitability rows={s.profitability} />
          </Card>

          <div className="grid gap-6 @[45rem]/page:grid-cols-2">
            <Card title="Devis" color="green" icon="quotes">
              <dl className="grid grid-cols-2 gap-3 text-sm">
                <div>
                  <dt className="text-slate-600">Taux de réussite</dt>
                  <dd className="text-lg font-bold">
                    {percent(s.quotes.success_rate_bp)}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-600">Délai moyen de réponse</dt>
                  <dd className="text-lg font-bold">
                    {s.quotes.average_decision_days == null
                      ? "—"
                      : daysText(s.quotes.average_decision_days)}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-600">Gagnés</dt>
                  <dd className="text-lg font-bold">
                    {formatCents(s.quotes.won_ht_cents)} HT
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-600">Perdus</dt>
                  <dd className="text-lg font-bold">
                    {formatCents(s.quotes.lost_ht_cents)} HT
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-600">Marge moyenne (pondérée)</dt>
                  <dd className="text-lg font-bold">
                    {percent(s.quotes.average_margin_bp)}
                  </dd>
                </div>
              </dl>
            </Card>
            <Card title="Contrats" color="green" icon="contracts">
              <dl className="grid grid-cols-2 gap-3 text-sm">
                <div>
                  <dt className="text-slate-600">Récurrent par an</dt>
                  <dd className="text-lg font-bold">
                    {formatCents(s.contracts.recurring_yearly_cents)} HT
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-600">Récurrent par mois</dt>
                  <dd className="text-lg font-bold">
                    {formatCents(s.contracts.recurring_monthly_cents)} HT
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-600">Passages faits / prévus</dt>
                  <dd className="text-lg font-bold">
                    {s.contracts.visits_done} / {s.contracts.visits_planned}
                  </dd>
                </div>
              </dl>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
