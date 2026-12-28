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

/** Visits as lines: day, hour and length, agents, state; each opens in the planning. On a
 * phone, the client and the agents have a line each: no name is cut. */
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
          className="relative flex flex-wrap items-center gap-x-3 gap-y-0.5 py-2.5 @2xl/page:gap-x-4"
        >
          <Link
            href={href(v.id)}
            className="font-semibold text-brand-navy underline after:absolute after:inset-0 @2xl/page:w-36"
          >
            {dayText(v.day)}
          </Link>
          <span className="text-sm text-slate-800 @2xl/page:w-32">
            {hourText(v.start_time)} · {durationText(v.duration_minutes)}
          </span>
          {showClient && (
            <span className="order-1 min-w-0 basis-full truncate text-sm text-slate-800 @2xl/page:order-none @2xl/page:flex-1 @2xl/page:basis-0">
              {v.client_name} — {v.title}
            </span>
          )}
          <span
            className={`order-1 min-w-0 basis-full text-sm @2xl/page:order-none @2xl/page:flex-1 @2xl/page:basis-0 ${v.agents.length ? "text-slate-800" : "font-semibold text-amber-800"}`}
          >
            {agentsText(v)}
          </span>
          <span className="ml-auto @2xl/page:ml-0">
            <Badge tone={visitTone(v.state)}>
              {VISIT_STATE_LABELS[v.state]}
            </Badge>
          </span>
        </li>
      ))}
    </ul>
  );
}
