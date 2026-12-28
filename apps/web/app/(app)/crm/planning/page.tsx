"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { StatTile } from "@/components/blocks";
import { MonthView } from "@/components/crm/month-view";
import { VisitList } from "@/components/crm/visit-list";
import { VisitPanel } from "@/components/crm/visit-panel";
import {
  Alert,
  Button,
  Card,
  Empty,
  Loading,
  PageTitle,
  Select,
} from "@/components/ui";
import {
  addDays,
  dayText,
  groupByAgent,
  hourText,
  mondayOf,
  monthOf,
  parisToday,
  weekDays,
} from "@/lib/crm-execution";
import { useApi } from "@/lib/hooks";
import type { CrmAgent, CrmToday, CrmVisit, VisitState } from "@/lib/types";

const CHIP: Record<VisitState, string> = {
  upcoming: "bg-slate-100 text-slate-800 ring-slate-300",
  in_progress: "bg-sky-50 text-sky-900 ring-sky-300",
  done: "bg-emerald-50 text-emerald-900 ring-emerald-300",
  late: "bg-red-50 text-red-900 ring-red-300",
  cancelled: "bg-white text-slate-500 line-through ring-slate-200",
};

export default function PlanningPage() {
  return (
    <Suspense>
      <Planning />
    </Suspense>
  );
}

function Planning() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const view =
    params.get("vue") === "semaine"
      ? "week"
      : params.get("vue") === "mois"
        ? "month"
        : "today";
  const passage = params.get("passage");
  const [version, setVersion] = useState(0);

  /** The same page with some parameters changed (null removes one). */
  const withParams = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(changes))
      if (v === null) next.delete(k);
      else next.set(k, v);
    const q = next.toString();
    return q ? `${pathname}?${q}` : pathname;
  };
  const open = (id: string) => withParams({ passage: id });

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <PageTitle
        title="Planning"
        intro="Les passages du jour, de la semaine et du mois : qui va où, qui a pointé, ce qui est en retard."
        icon="planning"
        color="green"
      />
      <div
        role="tablist"
        aria-label="Planning"
        className="flex gap-2 border-b border-slate-300"
      >
        {(
          [
            ["today", null, "Aujourd'hui"],
            ["week", "semaine", "Semaine"],
            ["month", "mois", "Mois"],
          ] as const
        ).map(([id, vue, label]) => (
          <button
            key={label}
            type="button"
            role="tab"
            aria-selected={view === id}
            onClick={() =>
              router.replace(
                withParams({
                  vue,
                  passage: null,
                }),
                { scroll: false },
              )
            }
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-semibold ${view === id ? "border-brand-navy text-brand-navy" : "border-transparent text-slate-600 hover:text-slate-900"}`}
          >
            {label}
          </button>
        ))}
      </div>
      {view === "month" ? (
        <MonthView
          key={version}
          month={
            /^20\d{2}-(0[1-9]|1[0-2])$/.test(params.get("mois") ?? "")
              ? (params.get("mois") as string)
              : monthOf(parisToday())
          }
          agentId={params.get("agent") ?? ""}
          go={(changes) =>
            router.replace(withParams(changes), { scroll: false })
          }
          week={(day) =>
            router.replace(
              withParams({
                vue: "semaine",
                semaine: mondayOf(day),
                mois: null,
              }),
              { scroll: false },
            )
          }
        />
      ) : view === "week" ? (
        <Week
          key={version}
          monday={mondayOf(params.get("semaine") ?? parisToday())}
          agentId={params.get("agent") ?? ""}
          go={(changes) =>
            router.replace(withParams(changes), { scroll: false })
          }
          open={open}
        />
      ) : (
        <Today key={version} open={open} />
      )}
      {passage && (
        <VisitPanel
          key={passage}
          visitId={passage}
          onClose={() =>
            router.replace(withParams({ passage: null }), { scroll: false })
          }
          onChanged={() => setVersion((n) => n + 1)}
        />
      )}
    </div>
  );
}

function Today({ open }: { open: (id: string) => string }) {
  const today = useApi<CrmToday>("/crm/visits/today");
  const t = today.data;
  if (today.error) return <Alert tone="danger">{today.error}</Alert>;
  if (!t) return <Loading />;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 @2xl/page:grid-cols-4 @2xl/page:gap-3">
        <StatTile
          label="Passages"
          value={String(t.count)}
          sub={dayText(t.day)}
        />
        <StatTile label="Faits" value={String(t.done)} tone="ok" />
        <StatTile label="En cours" value={String(t.in_progress)} />
        <StatTile
          label="En retard"
          value={String(t.late)}
          tone={t.late ? "danger" : "neutral"}
          sub="Plus de 15 min sans arrivée"
        />
      </div>
      <Card title="Aujourd'hui" color="green" icon="planning">
        <VisitList
          visits={t.visits}
          showClient
          href={open}
          empty="Aucun passage aujourd'hui."
        />
      </Card>
    </div>
  );
}

function Week({
  monday,
  agentId,
  go,
  open,
}: {
  monday: string;
  agentId: string;
  go: (changes: Record<string, string | null>) => void;
  open: (id: string) => string;
}) {
  const days = weekDays(monday);
  const agents = useApi<CrmAgent[]>("/crm/agents");
  const visits = useApi<CrmVisit[]>(
    `/crm/visits?from=${monday}&to=${days[6]}${agentId ? `&agent_id=${agentId}` : ""}`,
  );
  const thisWeek = mondayOf(parisToday());
  const shownAgents = (agents.data ?? []).filter(
    (a) => !agentId || a.id === agentId,
  );
  const rows = visits.data ? groupByAgent(visits.data, shownAgents) : [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            onClick={() => go({ semaine: addDays(monday, -7), passage: null })}
          >
            ← Semaine précédente
          </Button>
          <Button
            variant="secondary"
            disabled={monday === thisWeek}
            onClick={() => go({ semaine: null, passage: null })}
          >
            Cette semaine
          </Button>
          <Button
            variant="secondary"
            onClick={() => go({ semaine: addDays(monday, 7), passage: null })}
          >
            Semaine suivante →
          </Button>
        </div>
        <label className="w-full text-sm sm:w-64">
          <span className="mb-1 block font-medium text-slate-800">Agent</span>
          <Select
            value={agentId}
            onChange={(e) => go({ agent: e.target.value || null })}
          >
            <option value="">Tous les agents</option>
            {(agents.data ?? []).map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </Select>
        </label>
      </div>
      <p className="text-sm font-semibold text-slate-900">
        Semaine du {dayText(days[0])} au {dayText(days[6])}
      </p>
      {visits.error && <Alert tone="danger">{visits.error}</Alert>}
      {!visits.data ? (
        <Loading />
      ) : visits.data.length === 0 ? (
        <Empty>Aucun passage cette semaine.</Empty>
      ) : (
        <>
          <div className="hidden overflow-x-auto rounded-lg border border-slate-300 bg-white @2xl/page:block">
            <table className="w-full table-fixed border-collapse text-sm">
              <thead>
                <tr className="bg-slate-50 text-left text-xs font-semibold text-slate-600">
                  <th scope="col" className="w-36 px-3 py-2">
                    Agent
                  </th>
                  {days.map((d) => (
                    <th key={d} scope="col" className="px-2 py-2">
                      {dayText(d)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr
                    key={r.agentId ?? "none"}
                    className="border-t border-slate-200 align-top"
                  >
                    <th
                      scope="row"
                      className={`px-3 py-2 text-left font-semibold ${r.agentId ? "text-slate-900" : "text-amber-800"}`}
                    >
                      {r.name}
                    </th>
                    {days.map((d) => (
                      <td key={d} className="space-y-1 px-1.5 py-1.5">
                        {(r.days[d] ?? []).map((v) => (
                          <Link
                            key={v.id}
                            href={open(v.id)}
                            className={`block rounded px-1.5 py-1 text-xs ring-1 ring-inset hover:opacity-80 ${CHIP[v.state]}`}
                          >
                            <span className="font-semibold">
                              {hourText(v.start_time)}
                            </span>{" "}
                            {v.client_name}
                          </Link>
                        ))}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="space-y-4 @2xl/page:hidden">
            {days.map((d) => {
              const of = visits.data?.filter((v) => v.day === d) ?? [];
              if (of.length === 0) return null;
              return (
                <Card key={d} title={dayText(d)} color="green">
                  <VisitList visits={of} showClient href={open} />
                </Card>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
