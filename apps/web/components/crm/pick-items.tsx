"use client";

import { type FormEvent, useState } from "react";

import {
  Alert,
  Button,
  Card,
  Field,
  Input,
  Loading,
  Select,
} from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import {
  qtyField,
  qtyInput,
  quantityText,
  RHYTHM_LABELS,
} from "@/lib/logistics";
import type {
  CrmContracts,
  CrmProduct,
  CrmProjects,
  PickItem,
  Rhythm,
} from "@/lib/types";

const MAX_ITEMS = 50;

type Row = {
  key: string;
  product_id: string;
  quantity: string;
  rhythm: Rhythm;
};

let seq = 0;
const rowKey = () => `pick-${++seq}`;
const toRows = (items: PickItem[]): Row[] =>
  items.map((i) => ({
    key: rowKey(),
    product_id: i.product_id,
    quantity: qtyField(i.quantity),
    rhythm: i.rhythm,
  }));

/** « À emporter » on a contract or a work: what its visits take from the depot (article,
 * quantity, rhythm). Changing it changes the visits to come, never what is already loaded. */
export function PickItemsCard(
  props: { contractId: string } | { projectId: string },
) {
  const base =
    "contractId" in props
      ? `/crm/contracts/${props.contractId}/picks`
      : `/crm/projects/${props.projectId}/picks`;
  const items = useApi<PickItem[]>(base);
  const [editing, setEditing] = useState(false);

  return (
    <Card
      id="a-emporter"
      title="À emporter"
      color="green"
      icon="pick"
      actions={
        !editing &&
        items.data && (
          <Button variant="ghost" onClick={() => setEditing(true)}>
            {items.data.length ? "Modifier" : "Ajouter"}
          </Button>
        )
      }
    >
      {items.error && <Alert tone="danger">{items.error}</Alert>}
      {!items.data ? (
        <Loading />
      ) : editing ? (
        <PickItemsForm
          path={base}
          items={items.data}
          onSaved={(next) => {
            items.setData(next);
            setEditing(false);
          }}
          onCancel={() => setEditing(false)}
        />
      ) : items.data.length === 0 ? (
        <p className="text-sm text-slate-700">
          Ce que l&apos;agent prend au dépôt pour chaque passage (sacs, papier,
          matériel) : il le retrouve dans sa liste du jour.
        </p>
      ) : (
        <ul className="divide-y divide-slate-200 text-sm">
          {items.data.map((i) => (
            <li
              key={i.id}
              className="flex flex-wrap justify-between gap-2 py-2"
            >
              <span className="font-semibold text-slate-900">
                {i.product_name}
              </span>
              <span className="text-slate-700">
                {quantityText(i.quantity, i.unit)} · {RHYTHM_LABELS[i.rhythm]}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function PickItemsForm({
  path,
  items,
  onSaved,
  onCancel,
}: {
  path: string;
  items: PickItem[];
  onSaved: (items: PickItem[]) => void;
  onCancel: () => void;
}) {
  const products = useApi<CrmProduct[]>("/crm/products");
  const [rows, setRows] = useState<Row[]>(() => toRows(items));
  const [copying, setCopying] = useState(false);
  const save = useAction();

  const set = (k: string, patch: Partial<Row>) =>
    setRows((rs) => rs.map((r) => (r.key === k ? { ...r, ...patch } : r)));
  const unit = (id: string) =>
    products.data?.find((p) => p.id === id)?.unit ?? "";

  async function submit(e: FormEvent) {
    e.preventDefault();
    const out: { product_id: string; quantity: string; rhythm: Rhythm }[] = [];
    const seen = new Set<string>();
    for (const [i, r] of rows.entries()) {
      if (!r.product_id) {
        save.setError(`Ligne ${i + 1} : choisissez un article.`);
        return;
      }
      if (seen.has(r.product_id)) {
        save.setError(`Ligne ${i + 1} : cet article est déjà dans la liste.`);
        return;
      }
      seen.add(r.product_id);
      const q = qtyInput(r.quantity);
      if (q === null || q === "invalid" || Number(q) <= 0) {
        save.setError(`Ligne ${i + 1} : la quantité doit être plus de zéro.`);
        return;
      }
      out.push({ product_id: r.product_id, quantity: q, rhythm: r.rhythm });
    }
    const res = await save.run(() =>
      api<PickItem[]>(path, { method: "PUT", json: { items: out } }),
    );
    if (res) onSaved(res);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      {rows.length === 0 && (
        <p className="text-sm text-slate-600">
          Aucune ligne pour l&apos;instant.
        </p>
      )}
      <ul className="space-y-2">
        {rows.map((r, i) => (
          <li
            key={r.key}
            className="grid gap-2 @2xl/page:grid-cols-[minmax(0,1fr)_7rem_minmax(0,14rem)_auto] @2xl/page:items-end"
          >
            <Field label="Article" htmlFor={`${r.key}-product`}>
              <Select
                id={`${r.key}-product`}
                value={r.product_id}
                onChange={(e) => set(r.key, { product_id: e.target.value })}
              >
                <option value="">Choisir…</option>
                {(products.data ?? []).map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field
              label={`Quantité${unit(r.product_id) ? ` (${unit(r.product_id)})` : ""}`}
              htmlFor={`${r.key}-qty`}
            >
              <Input
                id={`${r.key}-qty`}
                inputMode="decimal"
                value={r.quantity}
                onChange={(e) => set(r.key, { quantity: e.target.value })}
              />
            </Field>
            <Field label="Quand" htmlFor={`${r.key}-rhythm`}>
              <Select
                id={`${r.key}-rhythm`}
                value={r.rhythm}
                onChange={(e) =>
                  set(r.key, { rhythm: e.target.value as Rhythm })
                }
              >
                {(Object.keys(RHYTHM_LABELS) as Rhythm[]).map((k) => (
                  <option key={k} value={k}>
                    {RHYTHM_LABELS[k]}
                  </option>
                ))}
              </Select>
            </Field>
            <Button
              type="button"
              variant="ghost"
              aria-label={`Retirer la ligne ${i + 1}`}
              onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))}
            >
              Retirer
            </Button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-2">
        {rows.length < MAX_ITEMS && (
          <Button
            type="button"
            variant="secondary"
            onClick={() =>
              setRows((rs) => [
                ...rs,
                {
                  key: rowKey(),
                  product_id: "",
                  quantity: "1",
                  rhythm: "each",
                },
              ])
            }
          >
            Ajouter
          </Button>
        )}
        <Button
          type="button"
          variant="ghost"
          aria-expanded={copying}
          onClick={() => setCopying((v) => !v)}
        >
          Reprendre la liste d&apos;un autre contrat
        </Button>
      </div>
      {copying && (
        <CopyFrom
          current={path}
          onPicked={(items) => {
            setRows(toRows(items));
            setCopying(false);
          }}
        />
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" busy={save.busy}>
          Enregistrer
        </Button>
        <Button variant="ghost" type="button" onClick={onCancel}>
          Annuler
        </Button>
      </div>
    </form>
  );
}

/** The list of another contract or work, copied into the screen (saved on « Enregistrer »). */
function CopyFrom({
  current,
  onPicked,
}: {
  current: string;
  onPicked: (items: PickItem[]) => void;
}) {
  const contracts = useApi<CrmContracts>("/crm/contracts");
  const projects = useApi<CrmProjects>("/crm/projects");
  const [source, setSource] = useState("");
  const load = useAction();

  async function copy() {
    if (!source) return;
    const res = await load.run(() => api<PickItem[]>(source));
    if (res) {
      if (res.length === 0) load.setError("Cette liste est vide.");
      else onPicked(res);
    }
  }

  return (
    <div className="flex flex-wrap items-end gap-2 rounded-md bg-slate-50 p-3">
      <Field label="Reprendre la liste de" htmlFor="pick-copy-source">
        <Select
          id="pick-copy-source"
          value={source}
          onChange={(e) => setSource(e.target.value)}
          className="w-80"
        >
          <option value="">Choisir…</option>
          <optgroup label="Contrats">
            {(contracts.data?.items ?? []).map((k) => {
              const p = `/crm/contracts/${k.id}/picks`;
              return p === current ? null : (
                <option key={k.id} value={p}>
                  {k.client_name} — {k.title}
                </option>
              );
            })}
          </optgroup>
          <optgroup label="Chantiers">
            {(projects.data?.items ?? []).map((w) => {
              const p = `/crm/projects/${w.id}/picks`;
              return p === current ? null : (
                <option key={w.id} value={p}>
                  {w.client_name} — {w.title}
                </option>
              );
            })}
          </optgroup>
        </Select>
      </Field>
      <Button
        type="button"
        variant="secondary"
        onClick={copy}
        busy={load.busy}
        disabled={!source}
      >
        Reprendre
      </Button>
      {load.error && <p className="text-sm text-red-700">{load.error}</p>}
    </div>
  );
}
