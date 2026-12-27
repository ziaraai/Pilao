"use client";

import { type FormEvent, useMemo, useState } from "react";

import { useSeesPrices } from "@/components/prices-only";
import { FileField, ToCheck } from "@/components/profile/item-form";
import { ReadIntoForm } from "@/components/profile/quick-read";
import { Alert, Button, Field, Input, Select, tableRow } from "@/components/ui";
import { api, apiDone } from "@/lib/api";
import { centsToInput, formatDateTimeShort, parseEuros } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import {
  byStorage,
  MOVE_LABELS,
  qtyField,
  qtyInput,
  quantityText,
} from "@/lib/logistics";
import { filledIn } from "@/lib/quick-read";
import type {
  CrmProduct,
  CrmSupplier,
  ProductKind,
  ProfileRead,
  StockMove,
  StockMoves,
} from "@/lib/types";

/** An article of the stock: what it is, its supplier, where it is kept, its alert. The
 * quantity at the depot is typed at creation only (then a count, a correction or a move). */
export function ArticleForm({
  product,
  onSaved,
  onCancel,
}: {
  product?: CrmProduct;
  onSaved: (product: CrmProduct) => void;
  onCancel: () => void;
}) {
  // the suppliers go with the orders: an account without the prices keeps the article's own
  const seesPrices = useSeesPrices();
  const suppliers = useApi<CrmSupplier[]>(seesPrices ? "/crm/suppliers" : null);
  const [kind, setKind] = useState<ProductKind>(product?.kind ?? "product");
  const [name, setName] = useState(product?.name ?? "");
  const [unit, setUnit] = useState(product?.unit ?? "");
  const [cost, setCost] = useState(centsToInput(product?.cost_cents));
  const [price, setPrice] = useState(centsToInput(product?.price_cents));
  const [supplier, setSupplier] = useState(product?.supplier_id ?? "");
  const [ref, setRef] = useState(product?.supplier_ref ?? "");
  const [storage, setStorage] = useState(product?.storage ?? "");
  const [alert, setAlert] = useState(qtyField(product?.alert_qty ?? null));
  const [reorder, setReorder] = useState(
    qtyField(product?.reorder_qty ?? null),
  );
  const [stock, setStock] = useState("");
  const [asked, setAsked] = useState<Asked>(() => askedOf(product));
  // a photo or a file read into the form (ADR-101): what is to be checked, and what to forget
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [readings, setReadings] = useState<string[]>([]);
  const save = useAction();
  const id = product ? `article-${product.id}` : "article-new";
  const equipment = kind === "equipment";
  const choices = (suppliers.data ?? []).filter(
    (s) => !s.archived || s.id === product?.supplier_id,
  );

  function take(read: ProfileRead) {
    const { values, notes } = filledIn({ name, ...asked }, read);
    const { name: named, ...others } = values;
    setName(named);
    setAsked(others);
    setNotes(notes);
    setReadings((ids) => [...ids, read.id]);
  }
  /** The file stays with the article that has it; the rest is erased. */
  const forget = () => {
    for (const readId of readings)
      void apiDone(`/profile/reads/${readId}`, { method: "DELETE" }).catch(
        () => {}, // erased by itself after a week
      );
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    const cents = cost.trim() ? parseEuros(cost) : 0;
    if (cents === null || cents < 0) {
      save.setError("Coût unitaire : écrivez un montant, par exemple 3,20.");
      return;
    }
    const sale = price.trim() ? parseEuros(price) : null;
    if (price.trim() && (sale === null || sale < 0)) {
      save.setError("Prix de vente : écrivez un montant, par exemple 4,50.");
      return;
    }
    const alertQty = equipment ? null : qtyInput(alert);
    const reorderQty = equipment ? null : qtyInput(reorder);
    const stockQty = product ? null : qtyInput(stock);
    if ([alertQty, reorderQty, stockQty].includes("invalid")) {
      save.setError("Quantités : écrivez un nombre, par exemple 2,5.");
      return;
    }
    if (reorderQty === "0") {
      save.setError("Quantité habituelle : plus de zéro, ou laissez vide.");
      return;
    }
    const json = {
      name,
      unit,
      kind,
      cost_cents: cents,
      price_cents: sale,
      supplier_id: supplier || null,
      supplier_ref: ref,
      storage,
      alert_qty: alertQty,
      reorder_qty: reorderQty,
      ...asked,
      ...(product ? {} : { stock_qty: stockQty }),
    };
    const res = await save.run(() =>
      product
        ? api<CrmProduct>(`/crm/products/${product.id}`, {
            method: "PUT",
            json,
          })
        : api<CrmProduct>("/crm/products", { json }),
    );
    if (!res) return;
    forget();
    onSaved(res);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <fieldset className="flex flex-wrap gap-4 text-sm">
        <legend className="sr-only">Sorte</legend>
        {(
          [
            ["product", "Produit", "se consomme : sacs, papier, nettoyant"],
            ["equipment", "Matériel", "part et revient : aspirateur, chariot"],
          ] as const
        ).map(([value, label, hint]) => (
          <label key={value} className="flex items-center gap-2">
            <input
              type="radio"
              name={`${id}-kind`}
              value={value}
              checked={kind === value}
              onChange={() => setKind(value)}
            />
            <span>
              <span className="font-semibold">{label}</span>{" "}
              <span className="text-slate-600">({hint})</span>
            </span>
          </label>
        ))}
      </fieldset>
      <ReadIntoForm key={kind} kind={kind} onRead={take} />
      {notes.file && <Alert tone="warning">{notes.file}</Alert>}
      <div className="grid gap-4 @2xl/page:grid-cols-4">
        <Field label="Article" htmlFor={`${id}-name`}>
          <Input
            id={`${id}-name`}
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            maxLength={120}
            placeholder={equipment ? "Autolaveuse" : "Sac poubelle 90 l"}
          />
        </Field>
        <Field label="Unité" htmlFor={`${id}-unit`}>
          <Input
            id={`${id}-unit`}
            value={unit}
            onChange={(e) => setUnit(e.target.value)}
            required
            maxLength={30}
            placeholder="rouleau, bidon, pièce…"
          />
        </Field>
        <Field label="Rangement" htmlFor={`${id}-storage`} hint="A1, Rayon B2…">
          <Input
            id={`${id}-storage`}
            value={storage}
            onChange={(e) => setStorage(e.target.value)}
            maxLength={50}
          />
        </Field>
        {!product && (
          <Field
            label={equipment ? "Nombre possédé" : "Au dépôt aujourd'hui"}
            htmlFor={`${id}-stock`}
            hint="Ensuite : Compter ou Corriger."
          >
            <Input
              id={`${id}-stock`}
              inputMode="decimal"
              value={stock}
              onChange={(e) => setStock(e.target.value)}
              placeholder="0"
            />
          </Field>
        )}
        {seesPrices ? (
          <Field label="Fournisseur" htmlFor={`${id}-supplier`}>
            <Select
              id={`${id}-supplier`}
              value={supplier}
              onChange={(e) => setSupplier(e.target.value)}
            >
              <option value="">Aucun</option>
              {choices.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          </Field>
        ) : (
          product?.supplier_name && (
            <Field label="Fournisseur" htmlFor={`${id}-supplier`}>
              <Input
                id={`${id}-supplier`}
                value={product.supplier_name}
                readOnly
              />
            </Field>
          )
        )}
        <Field label="Référence chez le fournisseur" htmlFor={`${id}-ref`}>
          <Input
            id={`${id}-ref`}
            value={ref}
            onChange={(e) => setRef(e.target.value)}
            maxLength={100}
          />
        </Field>
        {seesPrices && (
          <>
            <Field label="Coût unitaire HT (€)" htmlFor={`${id}-cost`}>
              <Input
                id={`${id}-cost`}
                inputMode="decimal"
                value={cost}
                onChange={(e) => setCost(e.target.value)}
                placeholder="3,20"
              />
            </Field>
            <Field
              label="Prix de vente HT (facultatif)"
              htmlFor={`${id}-price`}
              hint="Sinon, son coût majoré (Profil, Facturation)."
            >
              <Input
                id={`${id}-price`}
                inputMode="decimal"
                value={price}
                onChange={(e) => setPrice(e.target.value)}
                placeholder="4,50"
              />
            </Field>
          </>
        )}
        {!equipment && (
          <>
            <Field
              label="Seuil d'alerte"
              htmlFor={`${id}-alert`}
              hint="Sous ce reste, l'article est à commander."
            >
              <Input
                id={`${id}-alert`}
                inputMode="decimal"
                value={alert}
                onChange={(e) => setAlert(e.target.value)}
              />
            </Field>
            <Field
              label="Quantité habituelle à commander"
              htmlFor={`${id}-reorder`}
            >
              <Input
                id={`${id}-reorder`}
                inputMode="decimal"
                value={reorder}
                onChange={(e) => setReorder(e.target.value)}
              />
            </Field>
          </>
        )}
      </div>
      <AskedFields
        id={id}
        equipment={equipment}
        value={asked}
        notes={notes}
        onChange={setAsked}
      />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" busy={save.busy}>
          Enregistrer
        </Button>
        <Button
          variant="ghost"
          type="button"
          onClick={() => {
            forget();
            onCancel();
          }}
        >
          Annuler
        </Button>
      </div>
    </form>
  );
}

const ASKED = [
  "brand",
  "model",
  "usage",
  "standard",
  "sheet_file_id",
  "sheet_date",
  "category",
  "noise_db",
  "last_check_on",
  "ownership",
] as const;
type Asked = Record<(typeof ASKED)[number], string>;

function askedOf(product?: CrmProduct): Asked {
  return Object.fromEntries(
    ASKED.map((key) => [key, String(product?.[key] ?? "")]),
  ) as Asked;
}

/** What buyers ask about an article (ADR-099): typed here once, taken by the profile. An
 * emptied field is sent empty: the server reads it as « nothing ». */
function AskedFields({
  id,
  equipment,
  value,
  notes,
  onChange,
}: {
  id: string;
  equipment: boolean;
  value: Asked;
  notes: Record<string, string>;
  onChange: (value: Asked) => void;
}) {
  const field = (
    key: keyof Asked,
    label: string,
    placeholder?: string,
    type = "text",
  ) => (
    <ToCheck text={notes[key]}>
      <Field label={label} htmlFor={`${id}-${key}`}>
        <Input
          id={`${id}-${key}`}
          type={type}
          placeholder={placeholder}
          maxLength={300}
          value={value[key]}
          onChange={(e) => onChange({ ...value, [key]: e.target.value })}
        />
      </Field>
    </ToCheck>
  );
  return (
    <details
      className="rounded-md border border-slate-300 px-4 py-3"
      open={ASKED.some((key) => value[key] !== "") || undefined}
    >
      <summary className="cursor-pointer text-sm font-semibold text-slate-900">
        Pour vos appels d&apos;offres (facultatif)
      </summary>
      <p className="mt-1 text-sm text-slate-600">
        {equipment
          ? "La marque, le bruit et la vérification sont souvent demandés."
          : "La norme et la fiche de sécurité sont souvent demandées."}
      </p>
      <div className="mt-3 grid items-end gap-4 @2xl/page:grid-cols-4">
        {field("brand", "Marque", equipment ? "Nilfisk" : "Tork")}
        {field("model", equipment ? "Modèle" : "Référence du produit")}
        {equipment ? (
          <>
            {field("category", "Type de matériel", "Autolaveuse")}
            {field("noise_db", "Bruit en dB(A)", "68", "number")}
            {field("last_check_on", "Dernière vérification", undefined, "date")}
            <Field label="Propriété" htmlFor={`${id}-ownership`}>
              <Select
                id={`${id}-ownership`}
                value={value.ownership}
                onChange={(e) =>
                  onChange({ ...value, ownership: e.target.value })
                }
              >
                <option value="">Non précisé</option>
                <option value="owned">À l&apos;entreprise</option>
                <option value="rented">En location</option>
              </Select>
            </Field>
          </>
        ) : (
          <>
            {field("usage", "Usage", "Sols et surfaces")}
            {field("standard", "Norme ou écolabel", "Ecolabel européen")}
            <FileField
              id={`${id}-sheet`}
              label="Fiche de sécurité"
              value={value.sheet_file_id}
              onChange={(v) => onChange({ ...value, sheet_file_id: v })}
            />
            {field("sheet_date", "Date de la fiche", undefined, "date")}
          </>
        )}
      </div>
    </details>
  );
}

/** « Compter »: the counted quantity becomes the stock; the gap is an « Inventaire » move. */
export function CountForm({
  product,
  onSaved,
  onCancel,
}: {
  product: CrmProduct;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const [counted, setCounted] = useState("");
  const save = useAction();
  const id = `count-${product.id}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const quantity = qtyInput(counted);
    if (quantity === null || quantity === "invalid") {
      save.setError("Écrivez la quantité comptée, par exemple 12 ou 2,5.");
      return;
    }
    const res = await save.run(() =>
      api<CrmProduct>(`/crm/products/${product.id}/count`, {
        json: { quantity },
      }),
    );
    if (res) onSaved();
  }

  return (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <Field
        label={`Compté au dépôt (${product.unit})`}
        htmlFor={id}
        hint={`Aujourd'hui : ${quantityText(product.stock_qty, product.unit)}`}
      >
        <Input
          id={id}
          inputMode="decimal"
          value={counted}
          onChange={(e) => setCounted(e.target.value)}
          className="w-40"
          autoFocus
        />
      </Field>
      <Button type="submit" busy={save.busy}>
        Enregistrer le comptage
      </Button>
      <Button variant="ghost" type="button" onClick={onCancel}>
        Annuler
      </Button>
    </form>
  );
}

/** « Corriger »: an entry (+) or an exit (−) by hand, with a reason; products only. */
export function AdjustForm({
  product,
  onSaved,
  onCancel,
}: {
  product: CrmProduct;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const [way, setWay] = useState<"in" | "out">("out");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const save = useAction();
  const id = `adjust-${product.id}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const quantity = qtyInput(amount);
    if (quantity === null || quantity === "invalid" || Number(quantity) === 0) {
      save.setError("Écrivez une quantité, par exemple 2.");
      return;
    }
    if (!note.trim()) {
      save.setError("Donnez le motif (cassé, prêté, retrouvé…).");
      return;
    }
    const res = await save.run(() =>
      api<CrmProduct>(`/crm/products/${product.id}/adjust`, {
        json: { quantity: way === "out" ? `-${quantity}` : quantity, note },
      }),
    );
    if (res) onSaved();
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Sens" htmlFor={`${id}-way`}>
          <Select
            id={`${id}-way`}
            value={way}
            onChange={(e) => setWay(e.target.value as "in" | "out")}
            className="w-40"
          >
            <option value="out">Sortie (−)</option>
            <option value="in">Entrée (+)</option>
          </Select>
        </Field>
        <Field label={`Quantité (${product.unit})`} htmlFor={`${id}-qty`}>
          <Input
            id={`${id}-qty`}
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            className="w-32"
          />
        </Field>
        <Field label="Motif" htmlFor={`${id}-note`}>
          <Input
            id={`${id}-note`}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={200}
            placeholder="cassé, prêté…"
            className="w-64"
          />
        </Field>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" busy={save.busy}>
          Enregistrer la correction
        </Button>
        <Button variant="ghost" type="button" onClick={onCancel}>
          Annuler
        </Button>
      </div>
    </form>
  );
}

/** The article's moves, the newest first, 50 at a time. */
export function MovesList({ product }: { product: CrmProduct }) {
  const first = useApi<StockMoves>(`/crm/products/${product.id}/moves`);
  const [older, setOlder] = useState<StockMove[]>([]);
  const [more, setMore] = useState<boolean | null>(null);
  const load = useAction();
  const items = [...(first.data?.items ?? []), ...older];
  const hasMore = more ?? first.data?.more ?? false;

  async function seeMore() {
    const last = items[items.length - 1];
    if (!last) return;
    const res = await load.run(() =>
      api<StockMoves>(
        `/crm/products/${product.id}/moves?before=${encodeURIComponent(last.created_at)}`,
      ),
    );
    if (res) {
      setOlder((o) => [...o, ...res.items]);
      setMore(res.more);
    }
  }

  if (first.error) return <Alert tone="danger">{first.error}</Alert>;
  if (!first.data) return <p className="text-sm text-slate-600">Chargement…</p>;
  if (items.length === 0)
    return <p className="text-sm text-slate-600">Aucun mouvement.</p>;
  return (
    <div className="space-y-2">
      <ul className="rounded-md border border-slate-200">
        {items.map((m) => (
          <li
            key={m.id}
            className={`grid gap-x-4 gap-y-0.5 px-3 py-2 text-sm @2xl/page:grid-cols-[8rem_6rem_6rem_minmax(0,1fr)_9rem] ${tableRow}`}
          >
            <span className="text-slate-600">
              {formatDateTimeShort(m.created_at)}
            </span>
            <span className="font-semibold">{MOVE_LABELS[m.kind]}</span>
            <span
              className={
                Number(m.quantity) < 0 ? "text-red-700" : "text-green-800"
              }
            >
              {Number(m.quantity) > 0 ? "+" : ""}
              {quantityText(m.quantity, product.unit)}
            </span>
            <span className="truncate text-slate-800">{m.what}</span>
            <span className="text-slate-600">{m.who ?? ""}</span>
          </li>
        ))}
      </ul>
      {load.error && <Alert tone="danger">{load.error}</Alert>}
      {hasMore && (
        <Button variant="ghost" onClick={seeMore} busy={load.busy}>
          Voir plus
        </Button>
      )}
    </div>
  );
}

/** « Faire l'inventaire »: every article in the order of the storages, one box each; only the
 * boxes filled in change something. */
export function InventoryForm({
  products,
  onSaved,
  onCancel,
}: {
  products: CrmProduct[];
  onSaved: (changed: number) => void;
  onCancel: () => void;
}) {
  const ordered = useMemo(() => byStorage(products), [products]);
  const [counts, setCounts] = useState<Record<string, string>>({});
  const save = useAction();

  async function submit(e: FormEvent) {
    e.preventDefault();
    const lines: { product_id: string; quantity: string }[] = [];
    for (const p of ordered) {
      const typed = counts[p.id] ?? "";
      const quantity = qtyInput(typed);
      if (quantity === "invalid") {
        save.setError(
          `« ${p.name} » : écrivez un nombre, par exemple 12 ou 2,5.`,
        );
        return;
      }
      if (quantity !== null) lines.push({ product_id: p.id, quantity });
    }
    if (lines.length === 0) {
      save.setError("Remplissez au moins une case.");
      return;
    }
    const res = await save.run(() =>
      api<{ changed: number }>("/crm/stock/inventory", {
        json: { counts: lines },
      }),
    );
    if (res) onSaved(res.changed);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <p className="text-sm text-slate-700">
        Les articles sont dans l&apos;ordre des rangements. Une case vide ne
        change rien.
      </p>
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <ul className="max-h-[60vh] overflow-y-auto rounded-md border border-slate-200">
        {ordered.map((p) => (
          <li
            key={p.id}
            className={`grid grid-cols-[4.5rem_minmax(0,1fr)_7rem] items-center gap-3 px-3 py-2 ${tableRow}`}
          >
            <span className="text-sm font-semibold text-slate-700">
              {p.storage ?? "—"}
            </span>
            <label htmlFor={`inv-${p.id}`} className="min-w-0 text-sm">
              <span className="block truncate font-semibold text-slate-900">
                {p.name}
              </span>
              <span className="text-slate-600">
                aujourd&apos;hui {quantityText(p.stock_qty, p.unit)}
              </span>
            </label>
            <Input
              id={`inv-${p.id}`}
              inputMode="decimal"
              value={counts[p.id] ?? ""}
              onChange={(e) =>
                setCounts((c) => ({ ...c, [p.id]: e.target.value }))
              }
              aria-label={`Compté : ${p.name}`}
            />
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" busy={save.busy}>
          Enregistrer l&apos;inventaire
        </Button>
        <Button variant="ghost" type="button" onClick={onCancel}>
          Annuler
        </Button>
      </div>
    </form>
  );
}
