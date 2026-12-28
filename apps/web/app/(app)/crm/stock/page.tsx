"use client";

import Link from "next/link";
import { Suspense, useState } from "react";

import { StatTile } from "@/components/blocks";
import { ListFilterBar, useListFilters } from "@/components/crm/list-filters";
import {
  AdjustForm,
  ArticleForm,
  CountForm,
  InventoryForm,
  MovesList,
} from "@/components/crm/stock-forms";
import { ProfileLines } from "@/components/crm/profile-lines";
import { useSeesPrices } from "@/components/prices-only";
import { RestoreButton } from "@/components/crm/archives";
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
import { useAction, useApi } from "@/lib/hooks";
import { isNarrowed, matchesWords } from "@/lib/list-filters";
import {
  qtyText,
  quantityText,
  STOCK_FILTERS,
  STOCK_STATE_LABELS,
  stockFilterOf,
  stockStateTone,
} from "@/lib/logistics";
import type {
  CrmProduct,
  PreparedOrders,
  StockList,
  StockRow,
} from "@/lib/types";

const GRID =
  "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[minmax(0,1fr)_5rem_7rem_5rem_6rem_6rem_7rem]";

type Panel = "edit" | "count" | "moves" | "adjust";

export default function StockPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Stock />
    </Suspense>
  );
}

function Stock() {
  const seesPrices = useSeesPrices();
  const [filters, setFilters] = useListFilters(STOCK_FILTERS, "tout");
  const filter = stockFilterOf(filters.filter);
  const stock = useApi<StockList>(`/crm/stock?filter=${filter}`);
  const [adding, setAdding] = useState(false);
  const [counting, setCounting] = useState(false);
  const [counted, setCounted] = useState<number | null>(null);
  const [open, setOpen] = useState<{ id: string; what: Panel } | null>(null);
  const prepare = useAction();
  const [prepared, setPrepared] = useState<PreparedOrders | null>(null);

  const toggle = (id: string, what: Panel) =>
    setOpen((o) => (o?.id === id && o.what === what ? null : { id, what }));
  const done = () => {
    setOpen(null);
    stock.reload();
  };
  const rows = (stock.data?.rows ?? []).filter((r) =>
    matchesWords(filters.q, [
      r.product.name,
      r.product.storage,
      r.product.supplier_name,
      r.product.supplier_ref,
    ]),
  );

  async function onPrepare() {
    const res = await prepare.run(() =>
      api<PreparedOrders>("/crm/orders/prepare", { method: "POST" }),
    );
    if (res) setPrepared(res);
  }

  return (
    <div className="space-y-6">
      <PageTitle
        title="Stock"
        subtitle="Ce qu'il y a au dépôt, ce qu'il faut pour la semaine et ce qu'il faut commander."
        icon="stock"
        color="green"
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              variant="ghost"
              aria-expanded={counting}
              onClick={() => {
                setCounting((v) => !v);
                setCounted(null);
              }}
            >
              Faire l&apos;inventaire
            </Button>
            <Button aria-expanded={adding} onClick={() => setAdding((v) => !v)}>
              Nouvel article
            </Button>
          </div>
        }
      />

      {stock.data && (
        <div className="grid grid-cols-3 gap-3">
          <StatTile label="Articles" value={String(stock.data.articles)} />
          <StatTile
            label="À commander"
            value={String(stock.data.to_order)}
            tone={stock.data.to_order ? "warning" : "neutral"}
          />
          <StatTile
            label="À compter"
            value={String(stock.data.to_count)}
            sub="sous zéro"
            tone={stock.data.to_count ? "danger" : "neutral"}
          />
        </div>
      )}

      {stock.data && stock.data.to_order > 0 && (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3">
          <p className="text-sm text-amber-950">
            {stock.data.to_order === 1
              ? "1 article est à commander."
              : `${stock.data.to_order} articles sont à commander.`}{" "}
            {seesPrices &&
              "Un brouillon par fournisseur, avec la quantité proposée."}
          </p>
          {seesPrices && (
            <Button onClick={onPrepare} busy={prepare.busy}>
              Préparer les commandes
            </Button>
          )}
        </div>
      )}
      {prepare.error && <Alert tone="danger">{prepare.error}</Alert>}
      {prepared && (
        <Alert tone="ok">
          {prepared.orders.length === 0
            ? "Aucun brouillon à préparer."
            : `${prepared.orders.length} brouillon${prepared.orders.length > 1 ? "s" : ""} prêt${prepared.orders.length > 1 ? "s" : ""} : relisez-les avant de les passer. `}
          {prepared.orders.length > 0 && (
            <Link href="/crm/commandes" className="font-semibold underline">
              Voir les commandes
            </Link>
          )}
          {prepared.without_supplier.length > 0 && (
            <span className="block">
              Sans fournisseur : {prepared.without_supplier.join(", ")}.
            </span>
          )}
        </Alert>
      )}

      {adding && (
        <Card title="Nouvel article" color="green">
          <ArticleForm
            onSaved={() => {
              setAdding(false);
              stock.reload();
            }}
            onCancel={() => setAdding(false)}
          />
        </Card>
      )}
      {counting && (
        <Card title="Inventaire" color="green">
          {counted !== null ? (
            <div className="space-y-3">
              <Alert tone="ok">
                Inventaire enregistré :{" "}
                {counted === 0
                  ? "aucune quantité n'a changé."
                  : `${counted} article${counted > 1 ? "s" : ""} corrigé${counted > 1 ? "s" : ""}.`}
              </Alert>
              <Button variant="ghost" onClick={() => setCounting(false)}>
                Fermer
              </Button>
            </div>
          ) : (
            <Inventory
              onSaved={(n) => {
                setCounted(n);
                stock.reload();
              }}
              onCancel={() => setCounting(false)}
            />
          )}
        </Card>
      )}

      <ProfileLines onTaken={stock.reload} />

      <ListFilterBar
        label="Filtrer le stock"
        options={STOCK_FILTERS}
        value={filters}
        onChange={setFilters}
        search={{
          label: "Rechercher un article",
          placeholder: "Article, rangement, fournisseur…",
        }}
      />

      {stock.error && <Alert tone="danger">{stock.error}</Alert>}
      {!stock.data ? (
        <Loading />
      ) : rows.length === 0 ? (
        <Empty>
          {isNarrowed(filters)
            ? "Aucun article ne correspond à cette recherche."
            : filter === "all"
              ? "Ajoutez vos articles (sacs, papier, nettoyant, matériel) : où ils sont rangés, combien il y en a, quand commander."
              : "Aucun article ici."}
        </Empty>
      ) : (
        <Card
          title={`Articles (${rows.length})`}
          color="green"
          icon="stock"
          flush
        >
          <div
            aria-hidden="true"
            className={`hidden gap-x-4 px-5 py-2 @[58rem]/page:grid ${GRID} ${tableHead}`}
          >
            <span>Article</span>
            <span>Rangement</span>
            <span className="text-right">Au dépôt</span>
            <span className="text-right">Seuil</span>
            <span className="text-right">Besoin 7 j</span>
            <span className="text-right">En commande</span>
            <span>État</span>
          </div>
          <ul>
            {rows.map((r) => (
              <Row
                key={r.product.id}
                row={r}
                open={open?.id === r.product.id ? open.what : null}
                onToggle={(what) => toggle(r.product.id, what)}
                onDone={done}
              />
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

function Inventory({
  onSaved,
  onCancel,
}: {
  onSaved: (changed: number) => void;
  onCancel: () => void;
}) {
  const products = useApi<CrmProduct[]>("/crm/products");
  if (products.error) return <Alert tone="danger">{products.error}</Alert>;
  if (!products.data) return <Loading />;
  const active = products.data.filter((p) => !p.archived);
  if (active.length === 0)
    return <p className="text-sm text-slate-700">Aucun article à compter.</p>;
  return (
    <InventoryForm products={active} onSaved={onSaved} onCancel={onCancel} />
  );
}

function Row({
  row,
  open,
  onToggle,
  onDone,
}: {
  row: StockRow;
  open: Panel | null;
  onToggle: (what: Panel) => void;
  onDone: () => void;
}) {
  const p = row.product;
  const equipment = p.kind === "equipment";
  const negative = Number(p.stock_qty) < 0;
  return (
    <li className={tableRow}>
      <div
        className={`grid gap-x-4 gap-y-1 px-5 py-3 @[58rem]/page:items-center ${GRID}`}
      >
        <div className="min-w-0">
          <p className="font-semibold text-slate-900">
            {p.name} {equipment && <Badge tone="info">Matériel</Badge>}
          </p>
          {(p.supplier_name || p.supplier_ref) && (
            <p className="truncate text-sm text-slate-600">
              {[p.supplier_name, p.supplier_ref].filter(Boolean).join(" · ")}
            </p>
          )}
        </div>
        <p className="text-sm text-slate-800">
          <span className="@[58rem]/page:hidden">Rangement : </span>
          {p.storage ?? "—"}
        </p>
        <p
          className={`text-sm font-semibold @[58rem]/page:text-right ${negative ? "text-red-700" : "text-slate-900"}`}
        >
          <span className="font-normal @[58rem]/page:hidden">Au dépôt : </span>
          {quantityText(p.stock_qty, p.unit)}
        </p>
        <p className="text-sm text-slate-800 @[58rem]/page:text-right">
          <span className="@[58rem]/page:hidden">Seuil : </span>
          {p.alert_qty ? qtyText(p.alert_qty) : "—"}
        </p>
        <p className="text-sm text-slate-800 @[58rem]/page:text-right">
          <span className="@[58rem]/page:hidden">Besoin sur 7 jours : </span>
          {Number(row.need) ? qtyText(row.need) : "—"}
        </p>
        <p className="text-sm text-slate-800 @[58rem]/page:text-right">
          <span className="@[58rem]/page:hidden">En commande : </span>
          {Number(row.on_order) ? qtyText(row.on_order) : "—"}
        </p>
        <p className="text-sm">
          {row.state !== "ok" && !p.archived && (
            <Badge tone={stockStateTone(row.state)}>
              {STOCK_STATE_LABELS[row.state]}
              {row.suggested ? ` · ${qtyText(row.suggested)}` : ""}
            </Badge>
          )}
          {p.archived && <Badge>Archivé</Badge>}
        </p>
      </div>
      <div className="flex flex-wrap gap-2 px-5 pb-3">
        {!p.archived && (
          <>
            <Button
              variant="ghost"
              aria-expanded={open === "edit"}
              onClick={() => onToggle("edit")}
            >
              Modifier
            </Button>
            <Button
              variant="ghost"
              aria-expanded={open === "count"}
              onClick={() => onToggle("count")}
            >
              Compter
            </Button>
          </>
        )}
        <Button
          variant="ghost"
          aria-expanded={open === "moves"}
          onClick={() => onToggle("moves")}
        >
          Mouvements
        </Button>
        {!p.archived && !equipment && (
          <Button
            variant="ghost"
            aria-expanded={open === "adjust"}
            onClick={() => onToggle("adjust")}
          >
            Corriger
          </Button>
        )}
        {p.archived ? (
          <RestoreButton
            path={`/crm/products/${p.id}`}
            name={p.name}
            onRestored={onDone}
          />
        ) : (
          <DeleteButton
            variant="ghost"
            danger={false}
            label="Archiver"
            title={`Archiver « ${p.name} » ?`}
            onConfirm={async () => {
              await api(`/crm/products/${p.id}`, { method: "DELETE" });
              onDone();
            }}
          >
            <p>
              Il quitte le stock et les listes « à emporter ». Ses mouvements
              restent, et vous pouvez le remettre à tout moment (filtre «
              Archivés »).
            </p>
          </DeleteButton>
        )}
      </div>
      {open && (
        <div className="px-5 pb-4">
          {open === "edit" ? (
            <ArticleForm
              product={p}
              onSaved={onDone}
              onCancel={() => onToggle("edit")}
            />
          ) : open === "count" ? (
            <CountForm
              product={p}
              onSaved={onDone}
              onCancel={() => onToggle("count")}
            />
          ) : open === "adjust" ? (
            <AdjustForm
              product={p}
              onSaved={onDone}
              onCancel={() => onToggle("adjust")}
            />
          ) : (
            <MovesList product={p} />
          )}
        </div>
      )}
    </li>
  );
}
