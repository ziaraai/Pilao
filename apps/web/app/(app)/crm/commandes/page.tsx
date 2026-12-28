"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import {
  ExpectedText,
  NewOrderWindow,
  OrderStateBadge,
} from "@/components/crm/order-actions";
import { SupplierForm } from "@/components/crm/supplier-form";
import { ListFilterBar, useListFilters } from "@/components/crm/list-filters";
import { Archives } from "@/components/crm/archives";
import { DeleteButton } from "@/components/delete-button";
import {
  Alert,
  Badge,
  Button,
  Card,
  Empty,
  Loading,
  PageTitle,
  tableHead,
  tableRow,
} from "@/components/ui";
import { api } from "@/lib/api";
import { parisToday } from "@/lib/crm-execution";
import { formatCents, formatDate } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { isNarrowed } from "@/lib/list-filters";
import { ORDER_FILTERS, ordersPath } from "@/lib/logistics";
import type { CrmOrder, CrmSupplier, PreparedOrders } from "@/lib/types";

const GRID =
  "@2xl/page:grid-cols-3 @5xl/page:grid-cols-[8rem_minmax(0,1fr)_minmax(0,1fr)_6rem_8rem_7rem_7rem_8rem]";
const SUPPLIER_GRID =
  "@2xl/page:grid-cols-3 @5xl/page:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_6rem_6rem_minmax(0,12rem)]";

export default function OrdersPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Orders />
    </Suspense>
  );
}

function Orders() {
  const router = useRouter();
  const params = useSearchParams();
  const tab = params.get("onglet") === "fournisseurs" ? "suppliers" : "orders";
  return (
    <div className="space-y-6">
      <PageTitle
        title="Commandes"
        subtitle="Vos commandes aux fournisseurs : préparées depuis le stock, envoyées sur votre clic, reçues au dépôt ou sur un chantier."
        icon="orders"
        color="green"
      />
      <div
        role="tablist"
        aria-label="Commandes"
        className="flex gap-2 border-b border-slate-300"
      >
        {(
          [
            ["orders", "Commandes", "/crm/commandes"],
            ["suppliers", "Fournisseurs", "/crm/commandes?onglet=fournisseurs"],
          ] as const
        ).map(([id, label, href]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => router.replace(href, { scroll: false })}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-semibold ${tab === id ? "border-brand-navy text-brand-navy" : "border-transparent text-slate-600 hover:text-slate-900"}`}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === "orders" ? (
        <OrderList />
      ) : (
        <Suppliers shown={params.get("fournisseur")} />
      )}
    </div>
  );
}

function OrderList() {
  const [filters, setFilters] = useListFilters(ORDER_FILTERS, "toutes");
  const orders = useApi<CrmOrder[]>(ordersPath(filters));
  const all = useApi<CrmOrder[]>("/crm/orders");
  const [creating, setCreating] = useState(false);
  const prepare = useAction();
  const [prepared, setPrepared] = useState<PreparedOrders | null>(null);
  const today = parisToday();
  const late = (all.data ?? []).filter((o) => o.late).length;

  async function onPrepare() {
    const res = await prepare.run(() =>
      api<PreparedOrders>("/crm/orders/prepare", { method: "POST" }),
    );
    if (res) {
      setPrepared(res);
      orders.reload();
      all.reload();
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" onClick={onPrepare} busy={prepare.busy}>
          Préparer les commandes
        </Button>
        <Button onClick={() => setCreating(true)}>Nouvelle commande</Button>
      </div>
      {creating && <NewOrderWindow onClose={() => setCreating(false)} />}
      {prepare.error && <Alert tone="danger">{prepare.error}</Alert>}
      {prepared && (
        <Alert tone={prepared.orders.length ? "ok" : "info"}>
          {prepared.orders.length === 0
            ? "Aucun article à commander chez un fournisseur."
            : `Brouillons prêts : ${prepared.orders.map((o) => o.supplier.name).join(", ")}. Relisez-les avant de les passer.`}
          {prepared.without_supplier.length > 0 && (
            <span className="block">
              Sans fournisseur : {prepared.without_supplier.join(", ")}.
            </span>
          )}
        </Alert>
      )}
      {late > 0 && (
        <Alert tone="danger">
          {late === 1
            ? "1 commande en retard."
            : `${late} commandes en retard.`}
        </Alert>
      )}
      <ListFilterBar
        label="Filtrer les commandes"
        options={ORDER_FILTERS}
        value={filters}
        onChange={setFilters}
        search={{
          label: "Rechercher une commande",
          placeholder: "Numéro, fournisseur, article, chantier…",
        }}
        dates="Date de commande"
      />
      {orders.error && <Alert tone="danger">{orders.error}</Alert>}
      {!orders.data ? (
        <Loading />
      ) : orders.data.length === 0 ? (
        <Empty>
          {isNarrowed(filters)
            ? "Aucune commande ne correspond à cette recherche."
            : filters.filter === "toutes"
              ? "Aucune commande : « Préparer les commandes » fait un brouillon par fournisseur avec les articles à commander."
              : "Aucune commande ici."}
        </Empty>
      ) : (
        <Card
          title={`Commandes (${orders.data.length})`}
          color="green"
          icon="orders"
          flush
        >
          <div
            aria-hidden="true"
            className={`hidden gap-x-4 px-5 py-2 @5xl/page:grid ${GRID} ${tableHead}`}
          >
            <span>Numéro</span>
            <span>Fournisseur</span>
            <span>Destination</span>
            <span>Commandée</span>
            <span>Attendue</span>
            <span>Lignes reçues</span>
            <span className="text-right">Montant HT</span>
            <span>État</span>
          </div>
          <ul>
            {orders.data.map((o) => {
              const count = o.lines.length;
              const width = count ? (o.lines_received / count) * 100 : 0;
              return (
                <li
                  key={o.id}
                  className={`grid gap-x-4 gap-y-1 px-5 py-3 @5xl/page:items-center ${GRID} ${tableRow}`}
                >
                  <Link
                    href={`/crm/commandes/${o.id}`}
                    className="font-semibold text-brand-navy underline"
                  >
                    {o.number ?? "Brouillon"}
                  </Link>
                  <span className="truncate text-sm font-semibold text-slate-900">
                    {o.supplier.name}
                  </span>
                  <span className="truncate text-sm text-slate-700">
                    {o.destination === "depot"
                      ? "Dépôt"
                      : `Chantier · ${o.project?.title ?? ""}`}
                  </span>
                  <span className="text-sm text-slate-700">
                    {o.ordered_on ? formatDate(o.ordered_on) : "—"}
                  </span>
                  <ExpectedText order={o} today={today} />
                  <span className="text-sm text-slate-700">
                    {o.status === "draft" ? (
                      "—"
                    ) : (
                      <>
                        {o.lines_received} sur {count}
                        <span
                          aria-hidden="true"
                          className="mt-1 block h-1.5 w-20 rounded-full bg-slate-200"
                        >
                          <span
                            className="block h-1.5 rounded-full bg-green-600"
                            style={{ width: `${width}%` }}
                          />
                        </span>
                      </>
                    )}
                  </span>
                  <span className="text-sm @5xl/page:text-right">
                    {formatCents(o.total_ht_cents)}
                  </span>
                  <span>
                    <OrderStateBadge order={o} />
                  </span>
                </li>
              );
            })}
          </ul>
        </Card>
      )}
    </div>
  );
}

/** Runs once, when the row comes on the page. */
const bringIntoView = (row: HTMLElement | null) =>
  row?.scrollIntoView({ block: "center" });

/** ``shown``: the one the search or the assistant opened. */
function Suppliers({ shown }: { shown: string | null }) {
  const suppliers = useApi<CrmSupplier[]>("/crm/suppliers");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);

  const active = (suppliers.data ?? []).filter((s) => !s.archived);
  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Button aria-expanded={adding} onClick={() => setAdding((v) => !v)}>
          Nouveau fournisseur
        </Button>
      </div>
      {adding && (
        <Card title="Nouveau fournisseur" color="green">
          <SupplierForm
            onSaved={() => {
              setAdding(false);
              suppliers.reload();
            }}
            onCancel={() => setAdding(false)}
          />
        </Card>
      )}
      {suppliers.error && <Alert tone="danger">{suppliers.error}</Alert>}
      {!suppliers.data ? (
        <Loading />
      ) : active.length === 0 ? (
        <Empty>
          Ajoutez vos fournisseurs : leur e-mail reçoit le bon de commande sur
          votre clic, leur délai propose la date de livraison.
        </Empty>
      ) : (
        <Card title={`Fournisseurs (${active.length})`} color="green" flush>
          <div
            aria-hidden="true"
            className={`hidden gap-x-4 px-5 py-2 @5xl/page:grid ${SUPPLIER_GRID} ${tableHead}`}
          >
            <span>Fournisseur</span>
            <span>Contact</span>
            <span>E-mail</span>
            <span>Délai</span>
            <span>Commandes</span>
            <span />
          </div>
          <ul>
            {active.map((s) => (
              <li
                key={s.id}
                ref={s.id === shown ? bringIntoView : undefined}
                className={`${tableRow} ${s.id === shown ? "bg-emerald-50" : ""}`}
              >
                <div
                  className={`grid gap-x-4 gap-y-1 px-5 py-3 @5xl/page:items-center ${SUPPLIER_GRID}`}
                >
                  <p className="font-semibold text-slate-900">{s.name}</p>
                  <p className="text-sm text-slate-800">
                    {[s.contact_name, s.phone].filter(Boolean).join(" · ") ||
                      "—"}
                  </p>
                  <p className="truncate text-sm text-slate-800">
                    {s.email ?? <Badge tone="warning">sans e-mail</Badge>}
                  </p>
                  <p className="text-sm text-slate-800">
                    {s.delay_days != null ? `${s.delay_days} j` : "—"}
                  </p>
                  <p className="text-sm text-slate-800">{s.orders}</p>
                  <div className="flex flex-wrap gap-2 @5xl/page:justify-end">
                    <Button
                      variant="ghost"
                      aria-expanded={editing === s.id}
                      onClick={() =>
                        setEditing((e) => (e === s.id ? null : s.id))
                      }
                    >
                      Modifier
                    </Button>
                    <DeleteButton
                      variant="ghost"
                      danger={false}
                      label="Archiver"
                      title={`Archiver « ${s.name} » ?`}
                      onConfirm={async () => {
                        await api(`/crm/suppliers/${s.id}`, {
                          method: "DELETE",
                        });
                        suppliers.reload();
                      }}
                    >
                      <p>
                        Il n&apos;est plus proposé. Ses commandes restent, et
                        vous pouvez le remettre plus tard (« Fournisseurs
                        archivés », sous la liste).
                      </p>
                    </DeleteButton>
                  </div>
                </div>
                {editing === s.id && (
                  <div className="px-5 pb-4">
                    <SupplierForm
                      supplier={s}
                      onSaved={() => {
                        setEditing(null);
                        suppliers.reload();
                      }}
                      onCancel={() => setEditing(null)}
                    />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
      {suppliers.data && (
        <Archives
          id="fournisseurs-archives"
          path="/crm/suppliers"
          title="Fournisseurs archivés"
          version={suppliers.data.length}
          onRestored={suppliers.reload}
        />
      )}
    </div>
  );
}
