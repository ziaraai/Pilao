"use client";

import { type FormEvent, useState } from "react";

import { Alert, Badge, Button, Field, Input, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { PICK_SOURCE_LABELS, qtyInput, quantityText } from "@/lib/logistics";
import type { CrmProduct, VisitPick } from "@/lib/types";

/** The visit's list « à emporter » in the planning's panel: where each line comes from, the
 * box « chargé », « Rapporté au dépôt », a line added by the office. */
export function VisitPicks({
  visitId,
  editable,
}: {
  visitId: string;
  editable: boolean;
}) {
  const path = `/crm/visits/${visitId}/picks`;
  const lines = useApi<VisitPick[]>(path);
  const [adding, setAdding] = useState(false);
  const [back, setBack] = useState<string | null>(null);
  const act = useAction();

  async function call(url: string, method: "POST" | "DELETE", json?: unknown) {
    const res = await act.run(() => api<VisitPick[]>(url, { method, json }));
    if (res) lines.setData(res);
    return res;
  }

  return (
    <section className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-bold text-slate-900">À emporter</h3>
        {editable && (
          <Button
            variant="ghost"
            aria-expanded={adding}
            onClick={() => setAdding((v) => !v)}
          >
            Ajouter une ligne
          </Button>
        )}
      </div>
      {(lines.error || act.error) && (
        <Alert tone="danger">{lines.error ?? act.error}</Alert>
      )}
      {adding && (
        <AddLine
          path={path}
          onAdded={(next) => {
            lines.setData(next);
            setAdding(false);
          }}
          onCancel={() => setAdding(false)}
        />
      )}
      {lines.data && lines.data.length === 0 && (
        <p className="text-sm text-slate-600">
          Rien à emporter pour ce passage.
        </p>
      )}
      <ul className="divide-y divide-slate-200">
        {(lines.data ?? []).map((l) => {
          const loaded = l.loaded_qty != null;
          const product = l.kind === "product";
          return (
            <li key={l.product_id} className="space-y-1 py-2">
              <div className="flex flex-wrap items-start gap-3">
                <input
                  type="checkbox"
                  className="mt-1 h-4 w-4"
                  aria-label={`Chargé : ${l.product_name}`}
                  checked={loaded}
                  disabled={!editable || act.busy}
                  onChange={() =>
                    call(
                      `${path}/${l.product_id}/load`,
                      loaded ? "DELETE" : "POST",
                    )
                  }
                />
                <div className="min-w-0 flex-1 text-sm">
                  <p className="font-semibold text-slate-900">
                    {quantityText(loaded ? l.loaded_qty! : l.quantity, l.unit)}{" "}
                    · {l.product_name}
                    {l.storage && (
                      <span className="font-normal text-slate-600">
                        {" "}
                        ({l.storage})
                      </span>
                    )}
                  </p>
                  <p className="flex flex-wrap gap-1">
                    {l.sources.map((s) => (
                      <Badge
                        key={s}
                        tone={s === "missing" ? "warning" : "neutral"}
                      >
                        {PICK_SOURCE_LABELS[s]}
                      </Badge>
                    ))}
                    {l.kind === "equipment" && (
                      <Badge tone="info">Matériel</Badge>
                    )}
                  </p>
                  {l.notes.length > 0 && (
                    <p className="text-slate-700">{l.notes.join(" · ")}</p>
                  )}
                  {loaded && (
                    <p className="text-slate-600">
                      Chargé{l.loaded_by ? ` par ${l.loaded_by}` : ""}
                      {Number(l.returned_qty) > 0 &&
                        ` · rapporté ${quantityText(l.returned_qty, l.unit)}`}
                    </p>
                  )}
                </div>
                <div className="flex flex-wrap gap-1">
                  {loaded && product && (
                    <Button
                      variant="ghost"
                      aria-expanded={back === l.product_id}
                      onClick={() =>
                        setBack((b) =>
                          b === l.product_id ? null : l.product_id,
                        )
                      }
                    >
                      Rapporté au dépôt
                    </Button>
                  )}
                  {editable &&
                    !loaded &&
                    l.added_ids.map((id) => (
                      <Button
                        key={id}
                        variant="ghost"
                        disabled={act.busy}
                        onClick={() => call(`${path}/extras/${id}`, "DELETE")}
                      >
                        Retirer l&apos;ajout
                      </Button>
                    ))}
                </div>
              </div>
              {back === l.product_id && (
                <GiveBack
                  unit={l.unit}
                  onSubmit={async (quantity) => {
                    const res = await call(
                      `${path}/${l.product_id}/return`,
                      "POST",
                      { quantity },
                    );
                    if (res) setBack(null);
                  }}
                  onCancel={() => setBack(null)}
                  busy={act.busy}
                />
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function AddLine({
  path,
  onAdded,
  onCancel,
}: {
  path: string;
  onAdded: (lines: VisitPick[]) => void;
  onCancel: () => void;
}) {
  const products = useApi<CrmProduct[]>("/crm/products");
  const [product, setProduct] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [note, setNote] = useState("");
  const save = useAction();

  async function submit(e: FormEvent) {
    e.preventDefault();
    const q = qtyInput(quantity);
    if (!product || q === null || q === "invalid" || Number(q) <= 0) {
      save.setError("Choisissez un article et une quantité.");
      return;
    }
    const res = await save.run(() =>
      api<VisitPick[]>(path, {
        json: { product_id: product, quantity: q, note },
      }),
    );
    if (res) onAdded(res);
  }

  return (
    <form onSubmit={submit} className="space-y-2 rounded-md bg-slate-50 p-3">
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_6rem]">
        <Field label="Article" htmlFor="visit-pick-product">
          <Select
            id="visit-pick-product"
            value={product}
            onChange={(e) => setProduct(e.target.value)}
          >
            <option value="">Choisir…</option>
            {(products.data ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Quantité" htmlFor="visit-pick-qty">
          <Input
            id="visit-pick-qty"
            inputMode="decimal"
            value={quantity}
            onChange={(e) => setQuantity(e.target.value)}
          />
        </Field>
      </div>
      <Field label="Note (facultative)" htmlFor="visit-pick-note">
        <Input
          id="visit-pick-note"
          value={note}
          maxLength={200}
          onChange={(e) => setNote(e.target.value)}
        />
      </Field>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="secondary" busy={save.busy}>
          Ajouter
        </Button>
        <Button type="button" variant="ghost" onClick={onCancel}>
          Annuler
        </Button>
      </div>
    </form>
  );
}

function GiveBack({
  unit,
  onSubmit,
  onCancel,
  busy,
}: {
  unit: string;
  onSubmit: (quantity: string) => Promise<void>;
  onCancel: () => void;
  busy: boolean;
}) {
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="flex flex-wrap items-end gap-2 pl-7"
      onSubmit={async (e) => {
        e.preventDefault();
        const q = qtyInput(value);
        if (q === null || q === "invalid" || Number(q) <= 0) {
          setError("Écrivez la quantité rapportée.");
          return;
        }
        setError(null);
        await onSubmit(q);
      }}
    >
      <Field
        label={`Rapporté (${unit})`}
        htmlFor="visit-pick-back"
        error={error}
      >
        <Input
          id="visit-pick-back"
          inputMode="decimal"
          className="w-28"
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
      </Field>
      <Button type="submit" variant="secondary" busy={busy}>
        Enregistrer
      </Button>
      <Button type="button" variant="ghost" onClick={onCancel}>
        Annuler
      </Button>
    </form>
  );
}
