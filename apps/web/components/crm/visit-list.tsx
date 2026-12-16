"use client";

import Link from "next/link";

import { Badge, Empty } from "@/components/ui";
import {
  VISIT_STATE_LABELS,
  dayText,
  durationText,
  hourText,
  visitTone,
} from "@/lib/crm-execution";
import type { CrmVisit } from "@/lib/types";

/** The agents of a visit, or « Sans agent » (to plan). */
export function agentsText(visit: CrmVisit): string {
  return visit.agents.length
    ? visit.agents.map((a) => a.name).join(", ")
    : "Sans agent";
}

/** Visits as lines: day, hour and length, agents, state; each opens in the planning. */
export function VisitList({
  visits,
  empty = "Aucun passage.",
  showClient = false,
  href = (id) => `/crm/planning?passage=${id}`,
}: {
  visits: CrmVisit[];
  empty?: string;
  showClient?: boolean;
  /** Where a visit opens (the planning's panel by default). */
  href?: (id: string) => string;
}) {
  if (visits.length === 0) return <Empty>{empty}</Empty>;
  return (
    <ul className="divide-y divide-slate-200">
      {visits.map((v) => (
        <li
          key={v.id}
          className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2.5"
        >
          <Link
            href={href(v.id)}
            className="w-36 font-semibold text-brand-navy underline"
          >
            {dayText(v.day)}
          </Link>
          <span className="w-32 text-sm text-slate-800">
            {hourText(v.start_time)} · {durationText(v.duration_minutes)}
          </span>
          {showClient && (
            <span className="min-w-0 flex-1 truncate text-sm text-slate-800">
              {v.client_name} — {v.title}
            </span>
          )}
          <span
            className={`min-w-0 flex-1 text-sm ${v.agents.length ? "text-slate-800" : "font-semibold text-amber-800"}`}
          >
            {agentsText(v)}
          </span>
          <Badge tone={visitTone(v.state)}>{VISIT_STATE_LABELS[v.state]}</Badge>
        </li>
      ))}
    </ul>
  );
}
