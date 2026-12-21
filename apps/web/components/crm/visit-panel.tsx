"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useRef, useState } from "react";

import { VisitForm } from "@/components/crm/visit-form";
import {
  Alert,
  Badge,
  Button,
  Field,
  Input,
  Loading,
  Select,
} from "@/components/ui";
import { api, apiDone } from "@/lib/api";
import {
  VISIT_STATE_LABELS,
  addDays,
  clockText,
  dayText,
  durationText,
  hourText,
  parisInstant,
  parisToday,
  visitTone,
} from "@/lib/crm-execution";
import { VisitPicks } from "@/components/crm/visit-picks";
import { useAction, useApi } from "@/lib/hooks";
import { consumables } from "@/lib/logistics";
import type {
  CrmAgent,
  CrmProduct,
  CrmVisitAgent,
  CrmVisitDetail,
} from "@/lib/types";

/** One visit, opened from the planning (`?passage=`): change it, cancel or restore it, mark it
 * done, correct a clock, note the products used. A native modal `<dialog>` (Échap closes). */
export function VisitPanel({
  visitId,
  onClose,
  onChanged,
}: {
  visitId: string;
  onClose: () => void;
  onChanged: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);
  const visit = useApi<CrmVisitDetail>(`/crm/visits/${visitId}`);
  const agents = useApi<CrmAgent[]>("/crm/agents");
  const [editing, setEditing] = useState(false);
  const status = useAction();
  const v = visit.data;

  const update = (next: CrmVisitDetail) => {
    visit.setData(next);
    onChanged();
  };

  async function move(how: "cancel" | "restore" | "done") {
    if (how === "cancel" && !window.confirm("Annuler ce passage ?")) return;
    const next = await status.run(() =>
      api<CrmVisitDetail>(`/crm/visits/${visitId}/${how}`, { method: "POST" }),
    );
    if (next) update(next);
  }

  return (
    <dialog
      ref={ref}
      aria-labelledby="visit-panel-title"
      onClose={onClose}
      className="m-0 ml-auto h-full max-h-none w-full max-w-xl rounded-none p-0 shadow-xl backdrop:bg-slate-900/50 sm:rounded-l-lg"
    >
      <div className="space-y-5 p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2
              id="visit-panel-title"
              className="text-lg font-bold text-brand-navy"
            >
              {v ? `${v.client_name} — ${v.title}` : "Passage"}
            </h2>
            {v?.address && (
              <p className="text-sm text-slate-700">{v.address}</p>
            )}
          </div>
          <Button variant="ghost" onClick={() => ref.current?.close()}>
            Fermer
          </Button>
        </div>
        {visit.error && <Alert tone="danger">{visit.error}</Alert>}
        {!v ? (
          <Loading />
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-semibold text-slate-900">
                {dayText(v.day)} · {hourText(v.start_time)} ·{" "}
                {durationText(v.duration_minutes)}
              </span>
              <Badge tone={visitTone(v.state)}>
                {VISIT_STATE_LABELS[v.state]}
              </Badge>
              {v.edited && <Badge>Modifié à la main</Badge>}
            </div>
            <p className="text-sm">
              {v.contract_id ? (
                <Link
                  href={`/crm/contrats/${v.contract_id}`}
                  className="text-brand-navy underline"
                >
                  Voir le contrat
                </Link>
              ) : v.project_id ? (
                <Link
                  href={`/crm/chantiers/${v.project_id}`}
                  className="text-brand-navy underline"
                >
                  Voir le chantier
                </Link>
              ) : null}
            </p>
            {v.office_note && (
              <p className="rounded-md bg-slate-50 p-3 text-sm whitespace-pre-line text-slate-800">
                <span className="font-semibold">Consigne : </span>
                {v.office_note}
              </p>
            )}
            {status.error && <Alert tone="danger">{status.error}</Alert>}
            <div className="flex flex-wrap gap-2">
              {v.status === "planned" && (
                <>
                  <Button
                    variant="secondary"
                    aria-expanded={editing}
                    onClick={() => setEditing((e) => !e)}
                  >
                    Modifier le passage
                  </Button>
                  <Button busy={status.busy} onClick={() => move("done")}>
                    Marquer comme fait
                  </Button>
                  <Button
                    variant="danger"
                    disabled={status.busy}
                    onClick={() => move("cancel")}
                  >
                    Annuler ce passage
                  </Button>
                </>
              )}
              {v.status !== "planned" && (
                <Button
                  variant="secondary"
                  busy={status.busy}
                  onClick={() => move("restore")}
                >
                  Rétablir
                </Button>
              )}
            </div>
            {editing && agents.data && (
              <div className="rounded-md bg-slate-50 p-4">
                <VisitForm
                  visit={v}
                  agents={agents.data}
                  onSaved={() => {
                    setEditing(false);
                    visit.reload();
                    onChanged();
                  }}
                  onCancel={() => setEditing(false)}
                />
              </div>
            )}
            <section className="space-y-2">
              <h3 className="text-sm font-bold text-slate-900">Pointages</h3>
              {v.agents.length === 0 ? (
                <p className="text-sm font-semibold text-amber-800">
                  Sans agent : modifiez le passage pour en affecter un.
                </p>
              ) : (
                <ul className="divide-y divide-slate-200">
                  {v.agents.map((a) => (
                    <ClockRow
                      key={a.agent_id}
                      visit={v}
                      agent={a}
                      onSaved={update}
                    />
                  ))}
                </ul>
              )}
            </section>
            {v.agent_note && (
              <section className="space-y-1">
                <h3 className="text-sm font-bold text-slate-900">
                  Note de l&apos;agent
                </h3>
                <p className="text-sm whitespace-pre-line text-slate-800">
                  {v.agent_note}
                </p>
              </section>
            )}
            <VisitPicks
              visitId={v.id}
              editable={v.status !== "cancelled" && v.day >= parisToday()}
            />
            <Usages
              visit={v}
              onChanged={() => {
                visit.reload();
                onChanged();
              }}
            />
          </>
        )}
      </div>
    </dialog>
  );
}

/** One agent's arrival and departure (Paris hours), corrected by the office if need be. */
function ClockRow({
  visit,
  agent,
  onSaved,
}: {
  visit: CrmVisitDetail;
  agent: CrmVisitAgent;
  onSaved: (visit: CrmVisitDetail) => void;
}) {
  const [open, setOpen] = useState(false);
  const [arrived, setArrived] = useState(
    agent.arrived_at ? clockText(agent.arrived_at) : "",
  );
  const [left, setLeft] = useState(
    agent.left_at ? clockText(agent.left_at) : "",
  );
  const save = useAction();
  const id = `clock-${visit.id}-${agent.agent_id}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (left && !arrived) {
      save.setError("Un départ sans arrivée.");
      return;
    }
    // A departure before the arrival is after midnight: the next day.
    const leftDay = left && left < arrived ? addDays(visit.day, 1) : visit.day;
    const next = await save.run(() =>
      api<CrmVisitDetail>(`/crm/visits/${visit.id}/clock/${agent.agent_id}`, {
        method: "PUT",
        json: {
          arrived_at: arrived ? parisInstant(visit.day, arrived) : null,
          left_at: left ? parisInstant(leftDay, left) : null,
        },
      }),
    );
    if (next) {
      setOpen(false);
      onSaved(next);
    }
  }

  return (
    <li className="space-y-2 py-2">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
        <span className="min-w-0 flex-1 font-semibold text-slate-900">
          {agent.name}
        </span>
        <span>Arrivée {clockText(agent.arrived_at)}</span>
        <span>Départ {clockText(agent.left_at)}</span>
        {agent.corrected && <Badge tone="info">corrigé</Badge>}
        <Button
          variant="ghost"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
        >
          Corriger
        </Button>
      </div>
      {open && (
        <form
          onSubmit={submit}
          className="flex flex-wrap items-end gap-3 rounded-md bg-slate-50 p-3"
        >
          {save.error && (
            <div className="w-full">
              <Alert tone="danger">{save.error}</Alert>
            </div>
          )}
          <Field label="Arrivée" htmlFor={`${id}-in`}>
            <Input
              id={`${id}-in`}
              type="time"
              value={arrived}
              onChange={(e) => setArrived(e.target.value)}
              className="w-32"
            />
          </Field>
          <Field label="Départ" htmlFor={`${id}-out`}>
            <Input
              id={`${id}-out`}
              type="time"
              value={left}
              onChange={(e) => setLeft(e.target.value)}
              className="w-32"
            />
          </Field>
          <Button type="submit" busy={save.busy}>
            Enregistrer
          </Button>
        </form>
      )}
    </li>
  );
}

/** The products used on the visit: the agents' lines and the office's. */
function Usages({
  visit,
  onChanged,
}: {
  visit: CrmVisitDetail;
  onChanged: () => void;
}) {
  const products = useApi<CrmProduct[]>("/crm/products");
  const usable = products.data ? consumables(products.data) : null; // never a machine
  const [product, setProduct] = useState("");
  const [quantity, setQuantity] = useState("");
  const add = useAction();
  const remove = useAction();
  const id = `usage-${visit.id}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const q = Number(quantity.replace(",", "."));
    if (!product || !(q > 0)) {
      add.setError("Choisissez un produit et une quantité.");
      return;
    }
    const done = await add.run(() =>
      apiDone(`/crm/visits/${visit.id}/usages`, {
        json: { product_id: product, quantity: q },
      }),
    );
    if (done) {
      setQuantity("");
      onChanged();
    }
  }

  async function drop(usageId: string) {
    const done = await remove.run(() =>
      apiDone(`/crm/visits/${visit.id}/usages/${usageId}`, {
        method: "DELETE",
      }),
    );
    if (done) onChanged();
  }

  return (
    <section className="space-y-2">
      <h3 className="text-sm font-bold text-slate-900">Produits utilisés</h3>
      {remove.error && <Alert tone="danger">{remove.error}</Alert>}
      {visit.usages.length === 0 ? (
        <p className="text-sm text-slate-600">Aucun produit noté.</p>
      ) : (
        <ul className="divide-y divide-slate-200">
          {visit.usages.map((u) => (
            <li
              key={u.id}
              className="flex flex-wrap items-center gap-x-4 py-1.5 text-sm"
            >
              <span className="min-w-0 flex-1">
                {u.product_name} : {u.quantity.replace(".", ",")} {u.unit}
              </span>
              <span className="text-slate-600">{u.agent_name ?? "bureau"}</span>
              <Button
                variant="ghost"
                disabled={remove.busy}
                onClick={() => drop(u.id)}
              >
                Retirer
              </Button>
            </li>
          ))}
        </ul>
      )}
      {usable && usable.length > 0 ? (
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
          {add.error && (
            <div className="w-full">
              <Alert tone="danger">{add.error}</Alert>
            </div>
          )}
          <Field label="Produit" htmlFor={`${id}-product`}>
            <Select
              id={`${id}-product`}
              value={product}
              onChange={(e) => setProduct(e.target.value)}
              className="w-56"
            >
              <option value="">Choisir…</option>
              {usable.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.unit})
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Quantité" htmlFor={`${id}-quantity`}>
            <Input
              id={`${id}-quantity`}
              inputMode="decimal"
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              className="w-24"
            />
          </Field>
          <Button type="submit" variant="secondary" busy={add.busy}>
            Ajouter
          </Button>
        </form>
      ) : (
        products.data && (
          <p className="text-sm text-slate-600">
            Aucun produit : ajoutez-les dans{" "}
            <Link href="/crm/stock" className="underline">
              Stock
            </Link>
            .
          </p>
        )
      )}
    </section>
  );
}
