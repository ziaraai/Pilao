"use client";

import { type FormEvent, useState } from "react";

import { Alert, Button, Field, Input, Select, Textarea } from "@/components/ui";
import { agentApi } from "@/lib/agent-api";
import { errorMessage } from "@/lib/api";
import { clockText, hourText, mapsHref } from "@/lib/crm-execution";
import { consumables, qtyInput, qtyText } from "@/lib/logistics";
import type { AgentPage, AgentVisit } from "@/lib/types";

const BIG =
  "w-full rounded-xl px-4 py-4 text-lg font-bold shadow-sm disabled:opacity-60";

/** One visit on the agent's phone: where and when, « J'arrive » then « Je pars », then a note
 * and the products used. Never a price. */
export function AgentVisitCard({
  token,
  visit: v,
  pending,
  products,
  error,
  busy,
  onPress,
  onChanged,
  onReported,
}: {
  token: string;
  visit: AgentVisit;
  /** Presses waiting on the phone for the network. */
  pending: { arrive: string | null; leave: string | null };
  products: AgentPage["products"];
  error: string | null;
  busy: boolean;
  onPress: (kind: "arrive" | "leave") => void;
  onChanged: (visit: AgentVisit) => void;
  /** « Il manque… » changed: the lists « à emporter » are read again. */
  onReported?: () => void;
}) {
  const arrivedAt = v.my_arrived_at ?? pending.arrive;
  const leftAt = v.my_left_at ?? pending.leave;
  const canLeave =
    (v.can_leave || (pending.arrive !== null && !v.my_arrived_at)) && !leftAt;
  const canArrive = v.can_arrive && !arrivedAt;

  return (
    <article className="space-y-3 rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
      <div>
        <p className="text-xl font-bold text-slate-900">
          {hourText(v.start_time)} – {hourText(v.end_time)}
        </p>
        <p className="font-semibold text-slate-900">{v.client_name}</p>
        <p className="text-sm text-slate-700">{v.title}</p>
      </div>
      {v.address && (
        <p className="flex flex-wrap items-center gap-x-3 text-sm text-slate-800">
          <span>{v.address}</span>
          <a
            href={mapsHref(v.address)}
            target="_blank"
            rel="noreferrer noopener"
            className="font-semibold text-brand-navy underline"
          >
            Itinéraire
          </a>
        </p>
      )}
      {v.colleagues.length > 0 && (
        <p className="text-sm text-slate-700">
          Avec : {v.colleagues.join(", ")}
        </p>
      )}
      {v.office_note && (
        <p className="rounded-lg bg-amber-50 p-3 text-sm whitespace-pre-line text-amber-950 ring-1 ring-amber-200">
          {v.office_note}
        </p>
      )}
      {(arrivedAt || leftAt) && (
        <p className="text-sm font-semibold text-slate-900">
          {arrivedAt && (
            <>
              Arrivé à {clockText(arrivedAt)}
              {!v.my_arrived_at && (
                <span className="font-normal text-amber-800">
                  {" "}
                  (en attente d&apos;envoi)
                </span>
              )}
            </>
          )}
          {leftAt && (
            <>
              {" · "}Parti à {clockText(leftAt)}
              {!v.my_left_at && (
                <span className="font-normal text-amber-800">
                  {" "}
                  (en attente d&apos;envoi)
                </span>
              )}
            </>
          )}
        </p>
      )}
      {error && <Alert tone="danger">{error}</Alert>}
      {canArrive && (
        <button
          type="button"
          disabled={busy}
          onClick={() => onPress("arrive")}
          className={`${BIG} bg-emerald-600 text-white`}
        >
          J&apos;arrive
        </button>
      )}
      {canLeave && (
        <button
          type="button"
          disabled={busy}
          onClick={() => onPress("leave")}
          className={`${BIG} bg-brand-navy text-white`}
        >
          Je pars
        </button>
      )}
      {v.can_note && (
        <>
          <NoteBox token={token} visit={v} onChanged={onChanged} />
          <ProductsBox
            token={token}
            visit={v}
            products={products}
            onChanged={onChanged}
          />
        </>
      )}
      {(v.can_report || (v.missing ?? []).length > 0) && (
        <MissingBox
          token={token}
          visit={v}
          products={products}
          onChanged={(next) => {
            onChanged(next);
            onReported?.();
          }}
        />
      )}
    </article>
  );
}

/** « Il manque… »: what was missing on site goes to the next visit's list « à emporter ». */
function MissingBox({
  token,
  visit: v,
  products,
  onChanged,
}: {
  token: string;
  visit: AgentVisit;
  products: AgentPage["products"];
  onChanged: (visit: AgentVisit) => void;
}) {
  const [open, setOpen] = useState(false);
  const [product, setProduct] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const missing = v.missing ?? [];

  async function call(
    path: string,
    options: { method?: string; json?: unknown },
  ) {
    setBusy(true);
    setError(null);
    try {
      onChanged(await agentApi<AgentVisit>(token, path, options));
      return true;
    } catch (err) {
      setError(errorMessage(err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const q = qtyInput(quantity);
    if (!product || q === null || q === "invalid" || !(Number(q) > 0)) {
      setError("Choisissez un article et une quantité.");
      return;
    }
    if (
      await call(`/visits/${v.id}/missing`, {
        json: { product_id: product, quantity: q, note: note.trim() || null },
      })
    ) {
      setProduct("");
      setQuantity("1");
      setNote("");
      setOpen(false);
    }
  }

  return (
    <section className="space-y-2 border-t border-slate-200 pt-3">
      {missing.length > 0 && (
        <ul className="space-y-1">
          {missing.map((m) => (
            <li
              key={m.id}
              className="flex items-center justify-between gap-3 text-sm"
            >
              <span>
                <span className="font-semibold">Signalé : </span>
                {m.product_name} × {qtyText(m.quantity)}
                {m.note && <span className="text-slate-600"> — {m.note}</span>}
                {m.loaded && (
                  <span className="text-emerald-800"> (chargé)</span>
                )}
              </span>
              {v.can_report && !m.loaded && (
                <Button
                  variant="ghost"
                  disabled={busy}
                  onClick={() =>
                    call(`/visits/${v.id}/missing/${m.id}`, {
                      method: "DELETE",
                    })
                  }
                >
                  Retirer
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {error && <Alert tone="danger">{error}</Alert>}
      {v.can_report && !open && (
        <Button variant="secondary" onClick={() => setOpen(true)}>
          Il manque…
        </Button>
      )}
      {v.can_report && open && (
        <form onSubmit={submit} className="space-y-2">
          <p className="text-sm text-slate-700">
            Ce qui manque ici sera sur la liste « à emporter » du prochain
            passage.
          </p>
          <div className="grid grid-cols-[1fr_5rem] items-end gap-2">
            <Field label="Article" htmlFor={`missing-${v.id}`}>
              <Select
                id={`missing-${v.id}`}
                value={product}
                onChange={(e) => setProduct(e.target.value)}
              >
                <option value="">Choisir…</option>
                {products.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.unit})
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Quantité" htmlFor={`missing-qty-${v.id}`}>
              <Input
                id={`missing-qty-${v.id}`}
                inputMode="decimal"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
              />
            </Field>
          </div>
          <Field label="Note (facultatif)" htmlFor={`missing-note-${v.id}`}>
            <Input
              id={`missing-note-${v.id}`}
              value={note}
              maxLength={200}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Bidon presque vide, il en faut un neuf…"
            />
          </Field>
          <div className="flex gap-2">
            <Button type="submit" busy={busy}>
              Signaler
            </Button>
            <Button
              variant="ghost"
              type="button"
              onClick={() => {
                setOpen(false);
                setError(null);
              }}
            >
              Annuler
            </Button>
          </div>
        </form>
      )}
    </section>
  );
}

function NoteBox({
  token,
  visit: v,
  onChanged,
}: {
  token: string;
  visit: AgentVisit;
  onChanged: (visit: AgentVisit) => void;
}) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState(v.agent_note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onChanged(
        await agentApi<AgentVisit>(token, `/visits/${v.id}/note`, {
          method: "PUT",
          json: { note },
        }),
      );
      setOpen(false);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (!open)
    return (
      <div className="space-y-1">
        {v.agent_note && (
          <p className="text-sm whitespace-pre-line text-slate-800">
            <span className="font-semibold">Ma note : </span>
            {v.agent_note}
          </p>
        )}
        <Button variant="secondary" onClick={() => setOpen(true)}>
          {v.agent_note ? "Modifier la note" : "Ajouter une note"}
        </Button>
      </div>
    );
  return (
    <form onSubmit={submit} className="space-y-2">
      {error && <Alert tone="danger">{error}</Alert>}
      <Field label="Ma note pour le bureau" htmlFor={`note-${v.id}`}>
        <Textarea
          id={`note-${v.id}`}
          rows={3}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          maxLength={2000}
          placeholder="Porte fermée, produit manquant, tâche non faite…"
        />
      </Field>
      <div className="flex gap-2">
        <Button type="submit" busy={busy}>
          Enregistrer
        </Button>
        <Button variant="ghost" type="button" onClick={() => setOpen(false)}>
          Annuler
        </Button>
      </div>
    </form>
  );
}

function ProductsBox({
  token,
  visit: v,
  products,
  onChanged,
}: {
  token: string;
  visit: AgentVisit;
  products: AgentPage["products"];
  onChanged: (visit: AgentVisit) => void;
}) {
  const [product, setProduct] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function call(
    path: string,
    options: { method?: string; json?: unknown },
  ) {
    setBusy(true);
    setError(null);
    try {
      onChanged(await agentApi<AgentVisit>(token, path, options));
      return true;
    } catch (err) {
      setError(errorMessage(err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const q = Number(quantity.replace(",", "."));
    if (!product || !(q > 0)) {
      setError("Choisissez un produit et une quantité.");
      return;
    }
    if (
      await call(`/visits/${v.id}/usages`, {
        json: { product_id: product, quantity: q },
      })
    )
      setQuantity("1");
  }

  const usable = consumables(products); // a machine comes back: never noted as used
  if (usable.length === 0) return null;
  return (
    <section className="space-y-2 border-t border-slate-200 pt-3">
      <h3 className="text-sm font-bold text-slate-900">Produits utilisés</h3>
      {v.usages.length > 0 && (
        <ul className="space-y-1">
          {v.usages.map((u) => (
            <li
              key={u.id}
              className="flex items-center justify-between gap-3 text-sm"
            >
              <span>
                {u.product_name} : {u.quantity.replace(".", ",")} {u.unit}
              </span>
              <Button
                variant="ghost"
                disabled={busy}
                onClick={() =>
                  call(`/visits/${v.id}/usages/${u.id}`, { method: "DELETE" })
                }
              >
                Retirer
              </Button>
            </li>
          ))}
        </ul>
      )}
      {error && <Alert tone="danger">{error}</Alert>}
      <form
        onSubmit={submit}
        className="grid grid-cols-[1fr_5rem] items-end gap-2"
      >
        <Field label="Produit" htmlFor={`product-${v.id}`}>
          <Select
            id={`product-${v.id}`}
            value={product}
            onChange={(e) => setProduct(e.target.value)}
          >
            <option value="">Choisir…</option>
            {usable.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.unit})
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Quantité" htmlFor={`quantity-${v.id}`}>
          <Input
            id={`quantity-${v.id}`}
            inputMode="decimal"
            value={quantity}
            onChange={(e) => setQuantity(e.target.value)}
          />
        </Field>
        <Button
          type="submit"
          variant="secondary"
          busy={busy}
          className="col-span-2"
        >
          Ajouter
        </Button>
      </form>
    </section>
  );
}
