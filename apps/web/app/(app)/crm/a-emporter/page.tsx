"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import {
  Alert,
  Badge,
  Button,
  Card,
  Empty,
  Loading,
  PageTitle,
  Select,
} from "@/components/ui";
import { api } from "@/lib/api";
import { dayText, hourText, parisToday } from "@/lib/crm-execution";
import { useAction, useApi } from "@/lib/hooks";
import {
  byStorage,
  partsText,
  pickDayLabel,
  pickLoadPath,
  quantityText,
} from "@/lib/logistics";
import type { CrmAgent, PickDay, PickLine, PickList } from "@/lib/types";

export default function PicksPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Picks />
    </Suspense>
  );
}

function Picks() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const today = parisToday();
  const day = /^\d{4}-\d{2}-\d{2}$/.test(params.get("jour") ?? "")
    ? (params.get("jour") as string)
    : today;
  const agent = params.get("agent") ?? "";

  const withParams = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(changes))
      if (v === null || v === "") next.delete(k);
      else next.set(k, v);
    const q = next.toString();
    return q ? `${pathname}?${q}` : pathname;
  };

  const agents = useApi<CrmAgent[]>("/crm/agents");
  const query = new URLSearchParams({ day });
  if (agent) query.set("agent_id", agent);
  const picks = useApi<PickDay>(`/crm/picks?${query.toString()}`);

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <div className="print:hidden">
        <PageTitle
          title="À emporter"
          intro="Ce que chaque équipe charge au dépôt avant de partir, fait depuis le planning et les listes types des contrats et chantiers."
          icon="pick"
          color="green"
          actions={
            <Button variant="secondary" onClick={() => window.print()}>
              Imprimer
            </Button>
          }
        />
      </div>
      <h1 className="hidden text-xl font-bold print:block">
        À emporter — {dayText(day)}
      </h1>

      <div className="space-y-3 @2xl/page:flex @2xl/page:flex-wrap @2xl/page:items-end @2xl/page:gap-3 @2xl/page:space-y-0 print:hidden">
        <nav
          aria-label="Jours"
          className="-mx-4 flex gap-2 overflow-x-auto px-4 py-0.5 [scrollbar-width:none] @2xl/page:mx-0 @2xl/page:flex-wrap @2xl/page:p-0"
        >
          {(picks.data?.week ?? []).map((d) => {
            const active = d.day === day;
            return (
              <Link
                key={d.day}
                href={withParams({ jour: d.day === today ? null : d.day })}
                aria-current={active ? "page" : undefined}
                className={`shrink-0 rounded-md px-3 py-1.5 text-sm font-semibold whitespace-nowrap ring-1 ${
                  active
                    ? "bg-brand-navy text-white ring-brand-navy"
                    : "bg-white text-brand-navy ring-slate-300 hover:bg-slate-50"
                }`}
              >
                {pickDayLabel(d.day, today)}
                <span
                  className={`ml-2 text-xs font-normal ${active ? "text-white/80" : "text-slate-600"}`}
                >
                  {d.to_load === 0
                    ? "rien à charger"
                    : `${d.to_load} à charger`}
                </span>
              </Link>
            );
          })}
        </nav>
        <label className="flex items-center gap-2 text-sm text-slate-700 @2xl/page:ml-auto">
          Équipe
          <Select
            value={agent}
            onChange={(e) =>
              router.replace(withParams({ agent: e.target.value }))
            }
            aria-label="Équipe"
          >
            <option value="">Toute l&apos;équipe</option>
            {(agents.data ?? [])
              .filter((a) => !a.archived || a.id === agent)
              .map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
          </Select>
        </label>
      </div>

      {picks.error && <Alert tone="danger">{picks.error}</Alert>}
      {!picks.data && !picks.error && <Loading />}
      {picks.data && picks.data.lists.length === 0 && (
        <Empty>
          Rien à emporter ce jour-là : aucun passage n&apos;a de liste type ni
          de ligne ajoutée. La liste type se règle sur le contrat ou le
          chantier.
        </Empty>
      )}
      {picks.data?.lists.map((list) => (
        <ListCard
          key={list.agent_id ?? "none"}
          list={list}
          day={day}
          shown={agent}
          onChange={picks.setData}
        />
      ))}
    </div>
  );
}

function ListCard({
  list,
  day,
  shown,
  onChange,
}: {
  list: PickList;
  day: string;
  /** The agent the page shows ("" : the whole team). */
  shown: string;
  onChange: (d: PickDay) => void;
}) {
  const [open, setOpen] = useState(true);
  const done = list.total > 0 && list.loaded === list.total;
  const equipment = byStorage(list.lines.filter((l) => l.kind === "equipment"));
  const products = byStorage(list.lines.filter((l) => l.kind !== "equipment"));
  const width = list.total ? Math.round((list.loaded / list.total) * 100) : 0;

  return (
    <Card flush>
      <div className="break-inside-avoid">
        <button
          type="button"
          className="flex w-full flex-wrap items-center gap-3 px-5 py-4 text-left"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
        >
          <span className="flex-1">
            <span className="block font-semibold text-brand-navy">
              {list.agent_name}
            </span>
            <span className="block text-sm text-slate-700">
              {list.visits
                .map((v) => `${hourText(v.start_time)} ${v.client_name}`)
                .join(" · ")}
            </span>
          </span>
          <span className="w-40 text-sm text-slate-700">
            <span className="block">
              {list.loaded} sur {list.total} chargé{list.loaded > 1 ? "s" : ""}
            </span>
            <span
              className="mt-1 block h-1.5 overflow-hidden rounded-full bg-slate-200"
              aria-hidden="true"
            >
              <span
                className={`block h-full rounded-full ${done ? "bg-emerald-600" : "bg-brand-navy"}`}
                style={{ width: `${width}%` }}
              />
            </span>
          </span>
          {done && <Badge tone="ok">Tout est chargé</Badge>}
        </button>
        {open && (
          <div className="space-y-4 border-t border-slate-200 px-5 py-4">
            {equipment.length > 0 && (
              <Section
                title="Matériel"
                lines={equipment}
                list={list}
                day={day}
                shown={shown}
                onChange={onChange}
              />
            )}
            {products.length > 0 && (
              <Section
                title="Produits"
                lines={products}
                list={list}
                day={day}
                shown={shown}
                onChange={onChange}
              />
            )}
          </div>
        )}
      </div>
    </Card>
  );
}

function Section({
  title,
  lines,
  list,
  day,
  shown,
  onChange,
}: {
  title: string;
  lines: PickLine[];
  list: PickList;
  day: string;
  /** The agent the page shows ("" : the whole team). */
  shown: string;
  onChange: (d: PickDay) => void;
}) {
  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-600">
        {title}
      </h3>
      <ul className="divide-y divide-slate-100">
        {lines.map((line) => (
          <LineRow
            key={line.product_id}
            line={line}
            list={list}
            day={day}
            shown={shown}
            onChange={onChange}
          />
        ))}
      </ul>
    </div>
  );
}

function LineRow({
  line,
  list,
  day,
  shown,
  onChange,
}: {
  line: PickLine;
  list: PickList;
  day: string;
  /** The agent the page shows ("" : the whole team). */
  shown: string;
  onChange: (d: PickDay) => void;
}) {
  const action = useAction();
  const id = `load-${list.agent_id ?? "none"}-${line.product_id}`;
  const toggle = (loaded: boolean) =>
    action.run(async () => {
      const next = await api<PickDay>(pickLoadPath(shown), {
        method: "POST",
        json: {
          day,
          shown,
          agent_id: list.agent_id,
          product_id: line.product_id,
          loaded,
        },
      });
      onChange(next);
    });

  return (
    <li className="flex flex-wrap items-start gap-3 py-2">
      <input
        id={id}
        type="checkbox"
        className="mt-1 h-5 w-5 accent-brand-navy"
        checked={line.loaded}
        disabled={action.busy}
        onChange={(e) => toggle(e.target.checked)}
      />
      <label htmlFor={id} className="min-w-0 flex-1 cursor-pointer">
        <span
          className={`block ${line.loaded ? "text-slate-500 line-through" : "text-slate-900"}`}
        >
          <span className="font-semibold">
            {quantityText(line.quantity, line.unit)}
          </span>{" "}
          {line.name}
          {line.storage && (
            <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs font-semibold text-slate-700">
              {line.storage}
            </span>
          )}
        </span>
        {line.parts.length > 0 && (
          <span className="block text-sm text-slate-600">
            {partsText(line.parts)}
          </span>
        )}
      </label>
      {line.missing && <Badge tone="warning">Manque signalé</Badge>}
      {action.error && (
        <p className="w-full text-sm text-red-700" role="alert">
          {action.error}
        </p>
      )}
    </li>
  );
}
