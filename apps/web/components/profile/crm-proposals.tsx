"use client";

import Link from "next/link";
import { useState } from "react";

import { Alert, Button, Card, tableRow } from "@/components/ui";
import { api } from "@/lib/api";
import { formatCents } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import type { CrmProposalKind, CrmProposals } from "@/lib/types";

const KIND: Record<CrmProposalKind, string> = {
  staff: "Équipe",
  equipment: "Matériel",
  product: "Produit",
  reference: "Référence",
};

/**
 * What the CRM already holds and the profile does not (ADR-099): nothing enters the profile
 * without a click. A line taken stays linked: changed in the CRM, it is changed here.
 */
export function CrmProposalsCard({
  kinds,
  onChange,
}: {
  kinds: CrmProposalKind[];
  onChange: () => void;
}) {
  const state = useApi<CrmProposals>("/profile/crm-proposals");
  const [left, setLeft] = useState<Set<string>>(new Set()); // unticked
  const act = useAction();
  if (!state.data) return null;
  const items = state.data.items.filter((p) => kinds.includes(p.kind));
  const ticked = items.filter((p) => !left.has(p.source)).map((p) => p.source);
  const { dismissed, agents_without_qualification: unknown } = state.data;
  const team = kinds.includes("staff") && unknown > 0;

  async function send(what: "accept" | "dismiss" | "again") {
    const next = await act.run(() =>
      api<CrmProposals>(`/profile/crm-proposals/${what}`, {
        method: "POST",
        ...(what === "again" ? {} : { json: { sources: ticked } }),
      }),
    );
    if (!next) return;
    setLeft(new Set());
    state.setData(next);
    if (what === "accept") onChange();
  }

  const again = dismissed > 0 && (
    <button
      type="button"
      className="text-sm font-semibold text-sky-800 underline"
      onClick={() => send("again")}
    >
      Proposer de nouveau les lignes du CRM que vous n&apos;avez pas reprises (
      {dismissed})
    </button>
  );
  const nameless = team && (
    <p className="text-sm text-slate-700">
      {unknown === 1
        ? "Un agent de votre équipe n'a pas de qualification : il n'est pas compté."
        : `${unknown} agents de votre équipe n'ont pas de qualification : ils ne sont pas comptés.`}{" "}
      <Link href="/crm/equipe" className="font-semibold text-sky-800 underline">
        Compléter l&apos;équipe
      </Link>
    </p>
  );
  if (items.length === 0)
    return again || nameless || act.error ? (
      <div className="space-y-2">
        {nameless}
        {again}
        {act.error && <Alert tone="danger">{act.error}</Alert>}
      </div>
    ) : null;
  return (
    <Card title="Déjà dans votre CRM" color="blue">
      <div className="space-y-3">
        <p className="text-sm text-slate-700">
          Cochez ce qui doit servir dans vos appels d&apos;offres. Ces lignes
          suivent ensuite le CRM : vous ne les saisissez pas deux fois.
        </p>
        <ul className="-mx-5 border-y border-slate-200">
          {items.map((p) => (
            <li key={p.source} className={tableRow}>
              <label className="flex cursor-pointer items-start gap-3 px-5 py-2 text-sm">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={!left.has(p.source)}
                  onChange={(e) =>
                    setLeft((s) => {
                      const next = new Set(s);
                      if (e.target.checked) next.delete(p.source);
                      else next.add(p.source);
                      return next;
                    })
                  }
                />
                <span className="min-w-0">
                  <span className="font-semibold text-slate-900">
                    {p.title}
                  </span>{" "}
                  <span className="text-slate-600">({KIND[p.kind]})</span>
                  {(p.detail || p.amount_cents !== null) && (
                    <span className="block text-slate-700">
                      {[
                        p.detail,
                        p.amount_cents !== null &&
                          `${formatCents(p.amount_cents)} HT${p.source.startsWith("contract:") ? " par an" : ""}`,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  )}
                  {p.existing && (
                    <span className="block text-slate-600">
                      Déjà dans votre profil (« {p.existing} ») : la ligne sera
                      reliée, pas doublée.
                    </span>
                  )}
                </span>
              </label>
            </li>
          ))}
        </ul>
        {act.error && <Alert tone="danger">{act.error}</Alert>}
        <div className="flex flex-wrap gap-2">
          <Button
            busy={act.busy}
            disabled={ticked.length === 0}
            onClick={() => send("accept")}
          >
            Reprendre dans le profil ({ticked.length})
          </Button>
          <Button
            variant="ghost"
            busy={act.busy}
            disabled={ticked.length === 0}
            onClick={() => send("dismiss")}
          >
            Ne pas reprendre
          </Button>
        </div>
        {nameless}
        {again}
      </div>
    </Card>
  );
}
