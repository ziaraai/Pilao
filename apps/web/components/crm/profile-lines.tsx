"use client";

import { useState } from "react";

import { Alert, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { useMe } from "@/lib/auth";
import { useAction, useApi } from "@/lib/hooks";
import { hasModule } from "@/lib/modules";
import type { ProfileStockLine } from "@/lib/types";

/** The machines and products already typed in the profile, for a company that starts its stock
 * (ADR-099): taken here in one click, then changed here only. */
export function ProfileLines({ onTaken }: { onTaken: () => void }) {
  const { me } = useMe();
  const answers = hasModule(me.modules, "reponse"); // its profile holds the means
  const lines = useApi<ProfileStockLine[]>(
    answers ? "/crm/stock/profile-lines" : null,
  );
  const [left, setLeft] = useState<Set<string>>(new Set()); // unticked
  const take = useAction();
  if (!lines.data || lines.data.length === 0) return null;
  const ids = lines.data.map((l) => l.id).filter((id) => !left.has(id));
  const n = lines.data.length;
  return (
    <details className="rounded-lg border border-slate-300 bg-white px-4 py-3">
      <summary className="cursor-pointer text-sm font-semibold text-slate-900">
        {n === 1
          ? "1 article de votre profil n'est pas dans le stock"
          : `${n} articles de votre profil ne sont pas dans le stock`}
      </summary>
      <ul className="mt-3 space-y-1.5">
        {lines.data.map((line) => (
          <li key={line.id}>
            <label className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-1"
                checked={!left.has(line.id)}
                onChange={(e) =>
                  setLeft((s) => {
                    const next = new Set(s);
                    if (e.target.checked) next.delete(line.id);
                    else next.add(line.id);
                    return next;
                  })
                }
              />
              <span>
                <span className="font-semibold text-slate-900">
                  {line.name}
                </span>{" "}
                <span className="text-slate-600">
                  ({line.kind === "equipment" ? "matériel" : "produit"}
                  {line.detail ? `, ${line.detail}` : ""})
                </span>
              </span>
            </label>
          </li>
        ))}
      </ul>
      {take.error && <Alert tone="danger">{take.error}</Alert>}
      <Button
        className="mt-3"
        variant="secondary"
        busy={take.busy}
        disabled={ids.length === 0}
        onClick={async () => {
          const next = await take.run(() =>
            api<ProfileStockLine[]>("/crm/stock/profile-lines", {
              json: { ids },
            }),
          );
          if (!next) return;
          lines.setData(next);
          onTaken();
        }}
      >
        Mettre dans le stock ({ids.length})
      </Button>
    </details>
  );
}
