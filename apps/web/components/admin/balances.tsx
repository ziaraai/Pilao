"use client";

import { Loading, Card, Button } from "@/components/ui";
import { useAdminApi } from "@/lib/admin-auth";
import { formatDate } from "@/lib/format";
import { balanceLeft, isLow } from "@/lib/settings";
import type { AdminBalance } from "@/lib/types";

const SERVICES = {
  openrouter: {
    name: "OpenRouter",
    use: "les réponses, les analyses et les mémoires",
    account: "https://openrouter.ai/settings/credits",
  },
  elevenlabs: {
    name: "ElevenLabs",
    use: "la conversation en temps réel",
    account: "https://elevenlabs.io/app/subscription/api",
  },
};
type Service = keyof typeof SERVICES;

/** What is left on one account, asked to the service when the screen opens. */
export function Balance({ service }: { service: Service }) {
  const state = useAdminApi<AdminBalance>(
    `/admin/settings/balances/${service}`,
  );
  const { name, use, account } = SERVICES[service];
  const b = state.data;
  const low = b !== undefined && isLow(b);
  return (
    <div className="min-w-0 flex-1 basis-64 space-y-1">
      <p className="text-sm text-slate-600">
        <span className="font-semibold text-brand-navy">{name}</span>, pour{" "}
        {use}
      </p>
      {state.loading && !b ? (
        <Loading />
      ) : b === undefined ? (
        <p className="text-sm text-red-700">{state.error}</p>
      ) : !b.has_key ? (
        <p className="text-sm text-slate-700">Aucune clé enregistrée.</p>
      ) : b.left === null ? (
        <p className="text-sm text-red-700">{b.problem}</p>
      ) : (
        <>
          <p
            className={`text-2xl font-bold tabular-nums ${low ? "text-red-700" : "text-brand-navy"}`}
          >
            {balanceLeft(b)}
          </p>
          <p className="text-sm text-slate-700">
            {low && "Il reste peu : pensez à recharger. "}
            {b.renews_at && `Le forfait repart le ${formatDate(b.renews_at)}.`}
          </p>
        </>
      )}
      {b?.notes.map((note) => (
        <p key={note} className="text-sm text-amber-900">
          {note}
        </p>
      ))}
      <p className="flex flex-wrap items-center gap-x-3 text-sm">
        <a
          href={account}
          target="_blank"
          rel="noreferrer"
          className="font-semibold text-brand-navy underline"
        >
          Recharger chez {name}
        </a>
        {b?.has_key && (
          <Button variant="ghost" busy={state.loading} onClick={state.reload}>
            Actualiser
          </Button>
        )}
      </p>
    </div>
  );
}

export function BalancesCard() {
  return (
    <Card title="Ce qu'il vous reste" color="violet">
      <div className="flex flex-wrap gap-x-10 gap-y-6">
        <Balance service="openrouter" />
        <Balance service="elevenlabs" />
      </div>
    </Card>
  );
}
