"use client";

import { Alert, Button, Loading } from "@/components/ui";
import {
  OTHER_AGENT_COLOUR,
  agentColours,
  monthGrid,
  monthOf,
  parisToday,
  shiftMonth,
} from "@/lib/crm-execution";
import { useApi } from "@/lib/hooks";
import type { CrmAgent, CrmVisit } from "@/lib/types";

const WEEKDAYS = ["Lun.", "Mar.", "Mer.", "Jeu.", "Ven.", "Sam.", "Dim."];

function monthTitle(month: string): string {
  const text = new Intl.DateTimeFormat("fr-FR", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(`${month}-01T00:00:00Z`));
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** « Mois »: a square per day with its number of visits and its agents' dots; a click opens
 * the week of that day. */
export function MonthView({
  month,
  agentId,
  go,
  week,
}: {
  month: string;
  agentId: string;
  go: (changes: Record<string, string | null>) => void;
  /** The week view of a day. */
  week: (day: string) => void;
}) {
  const days = monthGrid(month);
  const agents = useApi<CrmAgent[]>("/crm/agents");
  const visits = useApi<CrmVisit[]>(
    `/crm/visits?from=${days[0]}&to=${days[days.length - 1]}${agentId ? `&agent_id=${agentId}` : ""}`,
  );
  const team = (agents.data ?? []).filter((a) => !a.archived);
  const colours = agentColours(team.map((a) => a.id));
  const today = parisToday();
  const byDay = new Map<string, CrmVisit[]>();
  for (const v of visits.data ?? []) {
    if (v.status === "cancelled") continue;
    byDay.set(v.day, [...(byDay.get(v.day) ?? []), v]);
  }
  const thisMonth = monthOf(today);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            onClick={() => go({ mois: shiftMonth(month, -1) })}
          >
            ← Mois précédent
          </Button>
          <Button
            variant="secondary"
            disabled={month === thisMonth}
            onClick={() => go({ mois: null })}
          >
            Ce mois-ci
          </Button>
          <Button
            variant="secondary"
            onClick={() => go({ mois: shiftMonth(month, 1) })}
          >
            Mois suivant →
          </Button>
        </div>
        <p className="text-base font-semibold text-slate-900">
          {monthTitle(month)}
        </p>
      </div>
      {team.length > 0 && (
        <ul
          aria-label="Couleur des agents"
          className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-700"
        >
          {team.map((a) => (
            <li key={a.id} className="flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className="inline-block h-2.5 w-2.5 rounded-full"
                style={{ background: colours[a.id] }}
              />
              {a.name}
            </li>
          ))}
        </ul>
      )}
      {visits.error && <Alert tone="danger">{visits.error}</Alert>}
      {!visits.data ? (
        <Loading />
      ) : (
        <div className="overflow-x-auto">
          <div className="grid min-w-[42rem] grid-cols-7 gap-1">
            {WEEKDAYS.map((d) => (
              <div
                key={d}
                className="px-1 pb-1 text-xs font-semibold text-slate-600"
              >
                {d}
              </div>
            ))}
            {days.map((day) => {
              const of = byDay.get(day) ?? [];
              const inMonth = monthOf(day) === month;
              const ids = [
                ...new Set(of.flatMap((v) => v.agents.map((a) => a.agent_id))),
              ];
              const names = [
                ...new Set(of.flatMap((v) => v.agents.map((a) => a.name))),
              ];
              const label = `${Number(day.slice(8))} — ${
                of.length
                  ? `${of.length} passage${of.length > 1 ? "s" : ""}${names.length ? ` (${names.join(", ")})` : ""}`
                  : "aucun passage"
              } — voir la semaine`;
              return (
                <button
                  key={day}
                  type="button"
                  aria-label={label}
                  title={label}
                  onClick={() => week(day)}
                  className={`flex min-h-20 flex-col items-start gap-1 rounded-md p-1.5 text-left ring-1 ring-inset hover:bg-sky-50 ${inMonth ? "bg-white ring-slate-300" : "bg-slate-50 ring-slate-200"} ${day === today ? "ring-2 ring-brand-navy" : ""}`}
                >
                  <span
                    className={`text-xs font-semibold ${inMonth ? "text-slate-900" : "text-slate-400"}`}
                  >
                    {Number(day.slice(8))}
                  </span>
                  {of.length > 0 && (
                    <span className="text-sm font-bold text-slate-900">
                      {of.length}{" "}
                      <span className="text-xs font-normal text-slate-600">
                        passage{of.length > 1 ? "s" : ""}
                      </span>
                    </span>
                  )}
                  {ids.length > 0 && (
                    <span className="flex flex-wrap gap-1" aria-hidden="true">
                      {ids.map((id) => (
                        <span
                          key={id}
                          className="inline-block h-2.5 w-2.5 rounded-full ring-2 ring-white"
                          style={{
                            background: colours[id] ?? OTHER_AGENT_COLOUR,
                          }}
                        />
                      ))}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
