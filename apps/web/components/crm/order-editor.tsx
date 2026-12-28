"use client";

import { type FormEvent, useState } from "react";

import { useQuestion } from "@/components/dialog";
import { Alert, Button, Field, Input, Select, Textarea } from "@/components/ui";
import { api, apiDone } from "@/lib/api";
import { centsToInput, formatCents, parseEuros } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { lineTotal } from "@/lib/invoices";
import { qtyField, qtyInput } from "@/lib/logistics";
import type {
  CrmOrder,
  CrmProduct,
  CrmProjects,
  CrmSupplier,
} from "@/lib/types";

const MAX_LINES = 100;

type LineDraft = {
  key: string;
  product_id: string | null;
  label: string;
  supplier_ref: string;
  unit: string;
  quantity: string;
  price: string; // euros as typed
};

let seq = 0;
const key = () => `line-${++seq}`;

function fromOrder(order: CrmOrder): LineDraft[] {
  return order.lines.map((l) => ({
    key: key(),
    product_id: l.product_id,
    label: l.label,
    supplier_ref: l.supplier_ref ?? "",
    unit: l.unit,
    quantity: qtyField(l.quantity),
    price: centsToInput(l.unit_cost_cents),
  }));
}

/** A draft order: supplier, destination, delivery, date, note and lines; « Enregistrer »,
 * « Passer la commande » (it takes its number BC-…), « Supprimer le brouillon ». */
export function OrderEditor({
  order,
  onSaved,
  onDeleted,
}: {
  order: CrmOrder;
  onSaved: (order: CrmOrder) => void;
  onDeleted: () => void;
}) {
  const suppliers = useApi<CrmSupplier[]>("/crm/suppliers");
  const products = useApi<CrmProduct[]>("/crm/products");
  const projects = useApi<CrmProjects>("/crm/projects");
  const [supplier, setSupplier] = useState(order.supplier.id);
  const [destination, setDestination] = useState(order.destination);
  const [project, setProject] = useState(order.project?.id ?? "");
  const [address, setAddress] = useState(order.delivery_address ?? "");
  const [expected, setExpected] = useState(order.expected_on ?? "");
  const [note, setNote] = useState(order.note ?? "");
  const [lines, setLines] = useState<LineDraft[]>(() => fromOrder(order));
  const [picked, setPicked] = useState("");
  const save = useAction();
  const [ask, question] = useQuestion();

  const set = (k: string, patch: Partial<LineDraft>) =>
    setLines((ls) => ls.map((l) => (l.key === k ? { ...l, ...patch } : l)));
  const total = lines.reduce((sum, l) => {
    const q = qtyInput(l.quantity);
    const cents = parseEuros(l.price);
    return q && q !== "invalid" && cents !== null
      ? sum + lineTotal(q, cents)
      : sum;
  }, 0);
  const available = (products.data ?? []).filter(
    (p) => !lines.some((l) => l.product_id === p.id),
  );
  const ownFirst = [...available].sort(
    (a, b) =>
      Number(b.supplier_id === supplier) - Number(a.supplier_id === supplier) ||
      a.name.localeCompare(b.name, "fr"),
  );
  // the order's own supplier stays choosable even if archived since
  const supplierChoices = [
    ...(suppliers.data ?? []),
    ...(suppliers.data?.some((s) => s.id === order.supplier.id)
      ? []
      : [order.supplier]),
  ];
  const openProjects = (projects.data?.items ?? []).filter(
    (p) => p.status !== "cancelled" || p.id === project,
  );

  function addArticle() {
    const p = products.data?.find((x) => x.id === picked);
    if (!p) return;
    setLines((ls) => [
      ...ls,
      {
        key: key(),
        product_id: p.id,
        label: p.name,
        supplier_ref: p.supplier_ref ?? "",
        unit: p.unit,
        quantity: qtyField(p.reorder_qty) || "1",
        price: centsToInput(p.cost_cents),
      },
    ]);
    setPicked("");
  }

  function addFree() {
    setLines((ls) => [
      ...ls,
      {
        key: key(),
        product_id: null,
        label: "",
        supplier_ref: "",
        unit: "",
        quantity: "1",
        price: "",
      },
    ]);
  }

  function body(): Record<string, unknown> | string {
    const rows = [];
    for (const [i, l] of lines.entries()) {
      const quantity = qtyInput(l.quantity);
      const cents = parseEuros(l.price || "0");
      if (!l.label.trim() || !l.unit.trim())
        return `Ligne ${i + 1} : donnez une désignation et une unité.`;
      if (quantity === null || quantity === "invalid" || Number(quantity) <= 0)
        return `Ligne ${i + 1} : la quantité doit être plus de zéro.`;
      if (cents === null || cents < 0)
        return `Ligne ${i + 1} : écrivez un prix, par exemple 3,20.`;
      rows.push({
        product_id: l.product_id,
        label: l.label,
        supplier_ref: l.supplier_ref,
        unit: l.unit,
        quantity,
        unit_cost_cents: cents,
      });
    }
    if (destination === "project" && !project)
      return "Choisissez le chantier où livrer.";
    return {
      supplier_id: supplier,
      destination,
      project_id: destination === "project" ? project : null,
      delivery_address: address,
      expected_on: expected || null,
      note,
      lines: rows,
    };
  }

  async function saveDraft(): Promise<CrmOrder | undefined> {
    const json = body();
    if (typeof json === "string") {
      save.setError(json);
      return undefined;
    }
    return save.run(() =>
      api<CrmOrder>(`/crm/orders/${order.id}`, { method: "PUT", json }),
    );
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const res = await saveDraft();
    if (res) onSaved(res);
  }

  function place() {
    if (lines.length === 0) {
      save.setError("Ajoutez au moins une ligne avant de passer la commande.");
      return;
    }
    ask({
      title: "Passer la commande ?",
      confirmLabel: "Passer la commande",
      danger: false,
      text: "Elle prend son numéro, ses lignes ne changent plus et le bon de commande se prépare. Rien ne part au fournisseur sans votre clic.",
      onConfirm: placeNow,
    });
  }

  async function placeNow() {
    const saved = await saveDraft();
    if (!saved) return;
    const placed = await save.run(() =>
      api<CrmOrder>(`/crm/orders/${order.id}/place`, { method: "POST" }),
    );
    if (placed) onSaved(placed);
  }

  const onDelete = () =>
    ask({
      title: "Supprimer ce brouillon de commande ?",
      confirmLabel: "Supprimer le brouillon",
      text: "Rien n'est parti chez le fournisseur.",
      onConfirm: async () => {
        await apiDone(`/crm/orders/${order.id}`, { method: "DELETE" });
        onDeleted();
      },
    });

  return (
    <>
      <form onSubmit={submit} className="space-y-5">
        {save.error && <Alert tone="danger">{save.error}</Alert>}
        <div className="grid gap-4 @2xl/page:grid-cols-3">
          <Field label="Fournisseur" htmlFor="order-supplier">
            <Select
              id="order-supplier"
              value={supplier}
              onChange={(e) => setSupplier(e.target.value)}
            >
              {supplierChoices.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Livrer" htmlFor="order-destination">
            <Select
              id="order-destination"
              value={destination}
              onChange={(e) =>
                setDestination(e.target.value as CrmOrder["destination"])
              }
            >
              <option value="depot">Au dépôt</option>
              <option value="project">Sur un chantier</option>
            </Select>
          </Field>
          {destination === "project" && (
            <Field
              label="Chantier"
              htmlFor="order-project"
              hint="L'achat compte dans sa marge, pas dans le stock."
            >
              <Select
                id="order-project"
                value={project}
                onChange={(e) => setProject(e.target.value)}
              >
                <option value="">Choisir…</option>
                {openProjects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.client_name} — {p.title}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          <Field label="Adresse de livraison" htmlFor="order-address">
            <Textarea
              id="order-address"
              rows={2}
              maxLength={500}
              value={address}
              onChange={(e) => setAddress(e.target.value)}
            />
          </Field>
          <Field label="Date souhaitée" htmlFor="order-expected">
            <Input
              id="order-expected"
              type="date"
              value={expected}
              onChange={(e) => setExpected(e.target.value)}
            />
          </Field>
          <Field label="Note pour le fournisseur" htmlFor="order-note">
            <Textarea
              id="order-note"
              rows={2}
              maxLength={2000}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </Field>
        </div>

        <div className="space-y-2">
          <h3 className="text-sm font-bold text-slate-900">
            Lignes ({lines.length})
          </h3>
          {lines.length === 0 && (
            <p className="text-sm text-slate-600">
              Ajoutez un article du stock ou une ligne libre.
            </p>
          )}
          <ul className="space-y-2">
            {lines.map((l, i) => (
              <li
                key={l.key}
                className="grid gap-2 rounded-md border border-slate-200 p-3 @2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[minmax(0,1fr)_7rem_6rem_6rem_7rem_6rem_auto] @2xl/page:items-end"
              >
                <Field label="Désignation" htmlFor={`${l.key}-label`}>
                  <Input
                    id={`${l.key}-label`}
                    value={l.label}
                    maxLength={300}
                    onChange={(e) => set(l.key, { label: e.target.value })}
                  />
                </Field>
                <Field label="Référence" htmlFor={`${l.key}-ref`}>
                  <Input
                    id={`${l.key}-ref`}
                    value={l.supplier_ref}
                    maxLength={100}
                    onChange={(e) =>
                      set(l.key, { supplier_ref: e.target.value })
                    }
                  />
                </Field>
                <Field label="Unité" htmlFor={`${l.key}-unit`}>
                  <Input
                    id={`${l.key}-unit`}
                    value={l.unit}
                    maxLength={30}
                    onChange={(e) => set(l.key, { unit: e.target.value })}
                  />
                </Field>
                <Field label="Quantité" htmlFor={`${l.key}-qty`}>
                  <Input
                    id={`${l.key}-qty`}
                    inputMode="decimal"
                    value={l.quantity}
                    onChange={(e) => set(l.key, { quantity: e.target.value })}
                  />
                </Field>
                <Field label="Prix unitaire HT" htmlFor={`${l.key}-price`}>
                  <Input
                    id={`${l.key}-price`}
                    inputMode="decimal"
                    value={l.price}
                    onChange={(e) => set(l.key, { price: e.target.value })}
                  />
                </Field>
                <p className="pb-2 text-sm font-semibold @[58rem]/page:text-right">
                  {(() => {
                    const q = qtyInput(l.quantity);
                    const c = parseEuros(l.price);
                    return q && q !== "invalid" && c !== null
                      ? formatCents(lineTotal(q, c))
                      : "—";
                  })()}
                </p>
                <Button
                  variant="ghost"
                  type="button"
                  aria-label={`Retirer la ligne ${i + 1}`}
                  onClick={() =>
                    setLines((ls) => ls.filter((x) => x.key !== l.key))
                  }
                >
                  Retirer
                </Button>
              </li>
            ))}
          </ul>
          {lines.length < MAX_LINES && (
            <div className="flex flex-wrap items-end gap-2">
              <Field label="Article du stock" htmlFor="order-pick">
                <Select
                  id="order-pick"
                  value={picked}
                  onChange={(e) => setPicked(e.target.value)}
                  className="w-72"
                >
                  <option value="">Choisir…</option>
                  {ownFirst.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                      {p.supplier_id === supplier ? "" : " (autre fournisseur)"}
                    </option>
                  ))}
                </Select>
              </Field>
              <Button
                type="button"
                variant="secondary"
                onClick={addArticle}
                disabled={!picked}
              >
                Ajouter un article
              </Button>
              <Button type="button" variant="ghost" onClick={addFree}>
                Ligne libre
              </Button>
            </div>
          )}
          <p className="text-right text-base font-bold text-slate-900">
            Total HT : {formatCents(total)}
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="secondary" busy={save.busy}>
            Enregistrer
          </Button>
          <Button type="button" onClick={place} busy={save.busy}>
            Passer la commande
          </Button>
          <Button type="button" variant="ghost" onClick={onDelete}>
            Supprimer le brouillon
          </Button>
        </div>
      </form>
      {question}
    </>
  );
}
