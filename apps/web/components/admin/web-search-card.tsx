"use client";

import { useState } from "react";

import { Alert, Button, Card } from "@/components/ui";
import { useAdminAction } from "@/lib/admin-auth";
import { api } from "@/lib/api";
import { outside } from "@/lib/assistant";
import { eur } from "@/lib/settings";
import type { AdminWebSearch, AdminWebSearchTest } from "@/lib/types";

type Run = (fn: () => Promise<unknown>) => Promise<boolean>;

/** The assistant's search on the Internet (ADR-088): on for every company, tried with a real
 * question. Its model is chosen above, with those of the other tasks. */
export function WebSearchCard({
  search,
  run,
}: {
  search: AdminWebSearch;
  run: Run;
}) {
  const [result, setResult] = useState<AdminWebSearchTest | null>(null);
  const trial = useAdminAction();

  return (
    <Card
      title="Recherche sur Internet de l'assistant"
      color="sky"
      id="internet"
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="min-w-0 flex-1 text-xs text-slate-600">
            Quand Pilao n&apos;a pas la réponse (l&apos;adresse d&apos;un
            consulat, un horaire, une règle), l&apos;assistant la cherche sur
            Internet et montre les sites. Seule la question est envoyée. Chaque
            recherche coûte environ un centime, payé avec votre compte
            OpenRouter.
          </p>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4"
              checked={search.enabled}
              aria-label="Recherche sur Internet active"
              onChange={(e) =>
                run(() =>
                  api("/admin/settings/web-search", {
                    method: "PUT",
                    json: { enabled: e.target.checked },
                  }),
                )
              }
            />
            Active
          </label>
        </div>
        <Button
          variant="secondary"
          busy={trial.busy}
          onClick={async () => {
            setResult(null);
            const r = await trial.run(() =>
              api<AdminWebSearchTest>("/admin/settings/web-search/test", {
                method: "POST",
              }),
            );
            if (r) setResult(r);
          }}
        >
          Essayer la recherche
        </Button>
        {trial.error && <Alert tone="danger">{trial.error}</Alert>}
        {result?.error && <Alert tone="danger">{result.error}</Alert>}
        {result?.ok && (
          <Alert tone="ok">
            <p>
              La recherche marche ({eur(result.cost_eur)}). Question : «{" "}
              {result.question} »
            </p>
            <p className="mt-1 whitespace-pre-line">{result.text}</p>
            <ul className="mt-1 list-disc pl-5">
              {result.sites.map((s) => (
                <li key={s.url} className="[overflow-wrap:anywhere]">
                  <a
                    href={outside(s.url) ?? undefined}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="underline"
                  >
                    {s.title}
                  </a>
                </li>
              ))}
            </ul>
          </Alert>
        )}
      </div>
    </Card>
  );
}
