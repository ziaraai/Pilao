"use client";

import Link from "next/link";

import { ExpectedText, OrderStateBadge } from "@/components/crm/order-actions";
import { Alert, Card, Empty, Loading } from "@/components/ui";
import { parisToday } from "@/lib/crm-execution";
import { formatCents } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { CrmOrder } from "@/lib/types";

/** The orders delivered to a work: they count in its margin, never in the depot's stock. */
export function ProjectOrdersCard({ projectId }: { projectId: string }) {
  const orders = useApi<CrmOrder[]>(`/crm/projects/${projectId}/orders`);
  const today = parisToday();
  return (
    <Card
      title="Achats du chantier"
      color="green"
      actions={
        <Link
          href="/crm/commandes"
          className="text-sm font-semibold text-brand-navy underline"
        >
          Commandes
        </Link>
      }
    >
      {orders.error && <Alert tone="danger">{orders.error}</Alert>}
      {!orders.data && !orders.error && <Loading />}
      {orders.data?.length === 0 && (
        <Empty>
          Aucune commande livrée sur ce chantier. Dans « Commandes », une
          commande peut être livrée au chantier : son montant compte alors dans
          la marge du chantier.
        </Empty>
      )}
      {orders.data && orders.data.length > 0 && (
        <ul className="divide-y divide-slate-100">
          {orders.data.map((o) => (
            <li key={o.id} className="flex flex-wrap items-center gap-3 py-2">
              <Link
                href={`/crm/commandes/${o.id}`}
                className="font-semibold text-brand-navy underline"
              >
                {o.number ?? "Brouillon"}
              </Link>
              <span className="text-sm text-slate-700">{o.supplier.name}</span>
              <OrderStateBadge order={o} />
              <ExpectedText order={o} today={today} />
              <span className="ml-auto text-sm font-semibold text-slate-900">
                {formatCents(o.total_ht_cents)} HT
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
