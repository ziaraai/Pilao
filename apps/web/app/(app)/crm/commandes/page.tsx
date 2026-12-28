"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import {
  ExpectedText,
  NewOrderWindow,
  OrderStateBadge,
} from "@/components/crm/order-actions";
import { SupplierForm } from "@/components/crm/supplier-form";
import {
  ListFilterBar,
  NothingFound,
  useListFilters,
} from "@/components/crm/list-filters";
import { Archives } from "@/components/crm/archives";
import { useMenu } from "@/components/crm/menu-tools";
import { OrderMenu } from "@/components/crm/order-menu";
import { ListHead, ListRow, RowCell, RowTitle } from "@/components/list-row";
import { type Notify, useNotice } from "@/components/notice";
import { RowMenu } from "@/components/row-menu";
import {
  Alert,
  Badge,
  Button,
  Card,
  Empty,
  Loading,
  PageTitle,
} from "@/components/ui";
import { api } from "@/lib/api";
import { parisToday } from "@/lib/crm-execution";
import { formatCents, formatDay } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { ORDER_FILTERS, ordersPath } from "@/lib/logistics";
import type { CrmOrder, CrmSupplier, PreparedOrders } from "@/lib/types";

const GRID =
  "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[8rem_minmax(0,1fr)_8.5rem_6.5rem_7rem_8rem_2.5rem]";
const SUPPLIER_GRID =
  "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_5rem_6rem_2.5rem]";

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
  const [notify, notice] = useNotice();
  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <PageTitle
        title="Commandes"
        intro="Vos commandes aux fournisseurs : préparées depuis le stock, envoyées sur votre clic, reçues au dépôt ou sur un chantier."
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
        <OrderList notify={notify} />
      ) : (
        <Suppliers shown={params.get("fournisseur")} notify={notify} />
      )}
      {notice}
    </div>
  );
}

function OrderList({ notify }: { notify: Notify }) {
  const [filters, setFilters] = useListFilters(ORDER_FILTERS, "en-cours");
  const orders = useApi<CrmOrder[]>(
    ordersPath(filters),
    (d) => d.some((o) => o.file_status === "making"), // its PDF, on its way
  );
  const all = useApi<CrmOrder[]>("/crm/orders");
  const [creating, setCreating] = useState(false);
  const prepare = useAction();
  const [prepared, setPrepared] = useState<PreparedOrders | null>(null);
  const today = parisToday();
  const late = (all.data ?? []).filter((o) => o.late).length;

  const reload = () => {
    orders.reload();
    all.reload();
  };

  async function onPrepare() {
    const res = await prepare.run(() =>
      api<PreparedOrders>("/crm/orders/prepare", { method: "POST" }),
    );
    if (res) {
      setPrepared(res);
      reload();
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2 @2xl/page:justify-end">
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
        <NothingFound
          value={filters}
          all="toutes"
          onChange={setFilters}
          nothing="Aucune commande ne correspond à cette recherche."
        >
          {filters.filter === "toutes" || filters.filter === "en-cours"
            ? `${filters.filter === "toutes" ? "Aucune commande" : "Aucune commande en cours"} : « Préparer les commandes » fait un brouillon par fournisseur avec les articles à commander.`
            : "Aucune commande ici."}
        </NothingFound>
      ) : (
        <Card
          title={`Commandes (${orders.data.length})`}
          color="green"
          icon="orders"
          flush
        >
          <ListHead grid={GRID} wide="58rem">
            <span>Numéro</span>
            <span>Fournisseur et destination</span>
            <span>Commandée, attendue</span>
            <span>Lignes reçues</span>
            <span className="text-right">Montant HT</span>
            <span>État</span>
          </ListHead>
          <ul>
            {orders.data.map((o) => {
              const count = o.lines.length;
              const width = count ? (o.lines_received / count) * 100 : 0;
              return (
                <ListRow
                  key={o.id}
                  grid={GRID}
                  wide="58rem"
                  menu={
                    <OrderMenu order={o} onChanged={reload} onNotice={notify} />
                  }
                >
                  <RowCell at="title">
                    <RowTitle href={`/crm/commandes/${o.id}`}>
                      {o.number ?? "Brouillon"}
                    </RowTitle>
                  </RowCell>
                  <RowCell at="line">
                    <p className="truncate font-semibold text-slate-900">
                      {o.supplier.name}
                    </p>
                    <p className="truncate text-slate-700">
                      {o.destination === "depot"
                        ? "Dépôt"
                        : `Chantier · ${o.project?.title ?? ""}`}
                    </p>
                  </RowCell>
                  <RowCell
                    at="fact"
                    className={`text-sm text-slate-800 ${o.expected_on && ["ordered", "partial"].includes(o.status) ? "" : "hidden @2xl/page:block"}`}
                  >
                    <p className="hidden @2xl/page:block">
                      {formatDay(o.ordered_on)}
                    </p>
                    {!o.late && (
                      <span className="@2xl/page:hidden">attendue </span>
                    )}
                    {o.ordered_on && <ExpectedText order={o} today={today} />}
                  </RowCell>
                  <RowCell
                    at="fact"
                    label="Lignes reçues"
                    none={o.status === "draft"}
                  >
                    {o.lines_received} sur {count}
                    <span
                      aria-hidden="true"
                      className="mt-1 hidden h-1.5 w-16 rounded-full bg-slate-200 @2xl/page:block"
                    >
                      <span
                        className="block h-1.5 rounded-full bg-green-600"
                        style={{ width: `${width}%` }}
                      />
                    </span>
                  </RowCell>
                  <RowCell
                    at="figure"
                    right
                    none={o.total_ht_cents == null}
                    className="text-sm font-semibold text-slate-900"
                  >
                    {formatCents(o.total_ht_cents)}
                    <span className="@[58rem]/page:hidden"> HT</span>
                  </RowCell>
                  <RowCell at="state">
                    <OrderStateBadge order={o} />
                  </RowCell>
                </ListRow>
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
function Suppliers({
  shown,
  notify,
}: {
  shown: string | null;
  notify: Notify;
}) {
  const suppliers = useApi<CrmSupplier[]>("/crm/suppliers");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);

  const { archive } = useMenu({
    onChanged: suppliers.reload,
    onNotice: notify,
  });
  const active = (suppliers.data ?? []).filter((s) => !s.archived);
  const edit = (id: string) => setEditing((e) => (e === id ? null : id));
  return (
    <div className="space-y-4">
      <div className="flex @2xl/page:justify-end">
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
          <ListHead grid={SUPPLIER_GRID} wide="58rem">
            <span>Fournisseur</span>
            <span>Contact</span>
            <span>E-mail</span>
            <span>Délai</span>
            <span>Commandes</span>
          </ListHead>
          <ul>
            {active.map((s) => (
              <ListRow
                key={s.id}
                grid={SUPPLIER_GRID}
                wide="58rem"
                rowRef={s.id === shown ? bringIntoView : undefined}
                className={s.id === shown ? "bg-emerald-50" : ""}
                menu={
                  <RowMenu
                    label={`Actions sur ${s.name}`}
                    items={[
                      {
                        label: "Modifier",
                        icon: "compose",
                        onSelect: () => setEditing(s.id),
                      },
                      {
                        label: "Archiver",
                        icon: "archive",
                        onSelect: () =>
                          archive(
                            `/crm/suppliers/${s.id}`,
                            `« ${s.name} » est archivé : ses commandes restent.`,
                          ),
                      },
                    ]}
                  />
                }
                below={
                  editing === s.id && (
                    <SupplierForm
                      supplier={s}
                      onSaved={() => {
                        setEditing(null);
                        suppliers.reload();
                      }}
                      onCancel={() => setEditing(null)}
                    />
                  )
                }
              >
                <RowCell at="title">
                  <RowTitle onOpen={() => edit(s.id)} open={editing === s.id}>
                    {s.name}
                  </RowTitle>
                </RowCell>
                <RowCell at="line" none={!s.contact_name && !s.phone}>
                  {[s.contact_name, s.phone].filter(Boolean).join(" · ")}
                </RowCell>
                <RowCell at="line" className="truncate text-sm text-slate-800">
                  {s.email ?? <Badge tone="warning">sans e-mail</Badge>}
                </RowCell>
                <RowCell at="fact" label="Délai" none={s.delay_days == null}>
                  {s.delay_days} j
                </RowCell>
                <RowCell at="fact" label="Commandes">
                  {s.orders}
                </RowCell>
              </ListRow>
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
