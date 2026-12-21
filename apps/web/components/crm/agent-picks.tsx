"use client";

import { useState } from "react";

import { Alert } from "@/components/ui";
import { agentApi } from "@/lib/agent-api";
import { ApiError, errorMessage } from "@/lib/api";
import { groupPicks, quantityText } from "@/lib/logistics";
import type { AgentPickDay, AgentPickLine } from "@/lib/types";

const OFFLINE = "Pas de réseau : cochez à nouveau dans un instant.";

/** « À emporter » on the agent's phone: today's or tomorrow's lines, in the depot's order,
 * equipment first; a tick says « chargé ». Never a price, a supplier or an order. */
export function AgentPicks({
  token,
  days,
  onChange,
}: {
  token: string;
  days: AgentPickDay[];
  onChange: (days: AgentPickDay[]) => void;
}) {
  const [index, setIndex] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (days.every((d) => d.lines.length === 0)) return null;
  const current = days[Math.min(index, days.length - 1)];
  const { equipment, products } = groupPicks(current.lines);
  const left = current.lines.filter((l) => !l.loaded).length;

  async function tick(line: AgentPickLine, loaded: boolean) {
    setBusy(line.product_id);
    setError(null);
    try {
      onChange(
        await agentApi<AgentPickDay[]>(token, "/picks", {
          json: { day: current.day, product_id: line.product_id, loaded },
        }),
      );
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 0
          ? OFFLINE
          : errorMessage(err),
      );
    } finally {
      setBusy(null);
    }
  }

  return (
    <section
      aria-label="À emporter"
      className="space-y-3 rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-200"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold text-slate-900">À emporter</h2>
        {days.length > 1 && (
          <div
            role="group"
            aria-label="Jour"
            className="inline-flex rounded-lg bg-slate-100 p-1"
          >
            {days.map((d, i) => (
              <button
                key={d.day}
                type="button"
                aria-pressed={i === index}
                onClick={() => setIndex(i)}
                className={`rounded-md px-3 py-1.5 text-sm font-semibold ${
                  i === index
                    ? "bg-white text-brand-navy shadow-sm"
                    : "text-slate-700"
                }`}
              >
                {i === 0 ? "Aujourd'hui" : "Demain"}
              </button>
            ))}
          </div>
        )}
      </div>
      {current.lines.length === 0 ? (
        <p className="text-sm text-slate-700">Rien à emporter ce jour-là.</p>
      ) : (
        <p className="text-sm text-slate-700">
          {left === 0
            ? "Tout est chargé."
            : `${left} ligne${left > 1 ? "s" : ""} à charger.`}
        </p>
      )}
      {error && <Alert tone="warning">{error}</Alert>}
      {equipment.length > 0 && (
        <Group
          title="Matériel"
          lines={equipment}
          busy={busy}
          onTick={(l, on) => void tick(l, on)}
        />
      )}
      {products.length > 0 && (
        <Group
          title="Produits"
          lines={products}
          busy={busy}
          onTick={(l, on) => void tick(l, on)}
        />
      )}
    </section>
  );
}

function Group({
  title,
  lines,
  busy,
  onTick,
}: {
  title: string;
  lines: AgentPickLine[];
  busy: string | null;
  onTick: (line: AgentPickLine, loaded: boolean) => void;
}) {
  return (
    <div className="space-y-1">
      <h3 className="text-sm font-bold text-slate-900">{title}</h3>
      <ul className="divide-y divide-slate-100">
        {lines.map((line) => {
          const id = `pick-${line.product_id}`;
          return (
            <li key={line.product_id} className="flex items-start gap-3 py-2">
              <input
                id={id}
                type="checkbox"
                className="mt-0.5 h-6 w-6 shrink-0 accent-emerald-600"
                checked={line.loaded}
                disabled={busy !== null}
                onChange={(e) => onTick(line, e.target.checked)}
              />
              <label htmlFor={id} className="min-w-0 flex-1">
                <span
                  className={`block ${line.loaded ? "text-slate-500 line-through" : "text-slate-900"}`}
                >
                  <span className="font-bold">
                    {quantityText(line.quantity, line.unit)}
                  </span>{" "}
                  {line.name}
                </span>
                <span className="block text-sm text-slate-600">
                  {[
                    line.storage && `Rangement ${line.storage}`,
                    line.clients.join(", "),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
                {line.missing && (
                  <span className="mt-0.5 inline-block rounded bg-amber-100 px-1.5 py-0.5 text-xs font-semibold text-amber-900">
                    Manque signalé
                  </span>
                )}
              </label>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
