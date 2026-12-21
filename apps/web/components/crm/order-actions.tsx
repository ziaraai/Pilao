"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Modal } from "@/components/crm/invoice-actions";
import {
  Alert,
  Badge,
  Button,
  Field,
  Input,
  Select,
  Textarea,
} from "@/components/ui";
import { api } from "@/lib/api";
import { formatCents } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import {
  expectedText,
  leftToReceive,
  orderStateLabel,
  orderTone,
  qtyField,
  qtyInput,
  quantityText,
  receiveAll,
} from "@/lib/logistics";
import type {
  CrmOrder,
  CrmOrderLine,
  CrmProjects,
  CrmSupplier,
  InvoiceEmail,
} from "@/lib/types";

export function OrderStateBadge({ order }: { order: CrmOrder }) {
  return (
    <Badge tone={orderTone(order)}>
      {order.late ? "En retard" : orderStateLabel(order)}
    </Badge>
  );
}

export function ExpectedText({
  order,
  today,
}: {
  order: CrmOrder;
  today: string;
}) {
  const text = expectedText(order, today);
  return (
    <span
      className={`text-sm ${order.late ? "font-semibold text-red-700" : "text-slate-700"}`}
    >
      {text}
    </span>
  );
}

/** « Nouvelle commande »: a supplier, the depot or a work; then the draft opens. */
export function NewOrderWindow({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const suppliers = useApi<CrmSupplier[]>("/crm/suppliers");
  const projects = useApi<CrmProjects>("/crm/projects");
  const [supplier, setSupplier] = useState("");
  const [destination, setDestination] = useState<"depot" | "project">("depot");
  const [project, setProject] = useState("");
  const create = useAction();
  const usable = (suppliers.data ?? []).filter((s) => !s.archived);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const res = await create.run(() =>
      api<CrmOrder>("/crm/orders", {
        json: {
          supplier_id: supplier,
          destination,
          project_id: destination === "project" ? project : null,
        },
      }),
    );
    if (res) router.push(`/crm/commandes/${res.id}`);
  }

  return (
    <Modal id="new-order" title="Nouvelle commande" onClose={onClose}>
      {suppliers.data && usable.length === 0 ? (
        <div className="space-y-3">
          <p className="text-sm text-slate-700">
            Ajoutez d&apos;abord un fournisseur (onglet « Fournisseurs »).
          </p>
          <Button variant="ghost" onClick={onClose}>
            Retour
          </Button>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {create.error && <Alert tone="danger">{create.error}</Alert>}
          <Field label="Fournisseur" htmlFor="new-order-supplier">
            <Select
              id="new-order-supplier"
              value={supplier}
              onChange={(e) => setSupplier(e.target.value)}
              required
            >
              <option value="">Choisir…</option>
              {usable.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          </Field>
          <fieldset className="space-y-2 text-sm">
            <legend className="font-medium text-slate-800">Livrer</legend>
            {(
              [
                ["depot", "Au dépôt"],
                ["project", "Sur un chantier"],
              ] as const
            ).map(([value, label]) => (
              <label key={value} className="flex items-center gap-2">
                <input
                  type="radio"
                  name="new-order-destination"
                  checked={destination === value}
                  onChange={() => setDestination(value)}
                />
                {label}
              </label>
            ))}
          </fieldset>
          {destination === "project" && (
            <Field label="Chantier" htmlFor="new-order-project">
              <Select
                id="new-order-project"
                value={project}
                onChange={(e) => setProject(e.target.value)}
                required
              >
                <option value="">Choisir…</option>
                {(projects.data?.items ?? [])
                  .filter((p) => p.status !== "cancelled")
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.client_name} — {p.title}
                    </option>
                  ))}
              </Select>
            </Field>
          )}
          <div className="flex flex-wrap justify-end gap-2">
            <Button type="button" variant="ghost" onClick={onClose}>
              Retour
            </Button>
            <Button
              type="submit"
              busy={create.busy}
              disabled={!supplier || (destination === "project" && !project)}
            >
              Créer le brouillon
            </Button>
          </div>
        </form>
      )}
    </Modal>
  );
}

/** « Réception » (or « Tout reçu », filled with what is left): « reçu aujourd'hui » line by
 * line, up to the remainder; a new price proposes to update the article's cost. */
export function ReceiveWindow({
  order,
  all,
  onDone,
  onClose,
}: {
  order: CrmOrder;
  all: boolean;
  onDone: (order: CrmOrder) => void;
  onClose: () => void;
}) {
  const open = order.lines.filter((l) => Number(leftToReceive(l)) > 0);
  const [typed, setTyped] = useState<Record<string, string>>(() =>
    all
      ? Object.fromEntries(
          receiveAll(order).map((e) => [e.line_id, qtyField(e.quantity)]),
        )
      : {},
  );
  const differs = (l: CrmOrderLine) =>
    l.product_id != null &&
    l.product_cost_cents != null &&
    l.product_cost_cents !== l.unit_cost_cents;
  const [update, setUpdate] = useState<Set<string>>(
    () => new Set(open.filter(differs).map((l) => l.id)),
  );
  const save = useAction();

  async function submit(e: FormEvent) {
    e.preventDefault();
    const lines: { line_id: string; quantity: string }[] = [];
    for (const l of open) {
      const q = qtyInput(typed[l.id] ?? "");
      if (q === "invalid") {
        save.setError(`« ${l.label} » : écrivez un nombre, par exemple 2,5.`);
        return;
      }
      if (q !== null && Number(q) > 0)
        lines.push({ line_id: l.id, quantity: q });
    }
    if (lines.length === 0) {
      save.setError("Écrivez au moins une quantité reçue.");
      return;
    }
    const got = new Set(lines.map((x) => x.line_id));
    const res = await save.run(() =>
      api<CrmOrder>(`/crm/orders/${order.id}/receive`, {
        json: {
          lines,
          update_cost_line_ids: [...update].filter((id) => got.has(id)),
        },
      }),
    );
    if (res) {
      onDone(res);
      onClose();
    }
  }

  return (
    <Modal
      id="order-receive"
      title={all ? "Tout reçu" : "Réception"}
      onClose={onClose}
    >
      <form onSubmit={submit} className="space-y-4">
        {save.error && <Alert tone="danger">{save.error}</Alert>}
        <ul className="space-y-3">
          {open.map((l) => (
            <li key={l.id} className="space-y-1">
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div className="min-w-0 text-sm">
                  <p className="font-semibold text-slate-900">{l.label}</p>
                  <p className="text-slate-600">
                    Reste {quantityText(leftToReceive(l), l.unit)}
                  </p>
                </div>
                <Field label="Reçu aujourd'hui" htmlFor={`receive-${l.id}`}>
                  <Input
                    id={`receive-${l.id}`}
                    inputMode="decimal"
                    className="w-28"
                    value={typed[l.id] ?? ""}
                    onChange={(e) =>
                      setTyped((t) => ({ ...t, [l.id]: e.target.value }))
                    }
                  />
                </Field>
              </div>
              {differs(l) && (
                <label className="flex items-center gap-2 text-sm text-slate-800">
                  <input
                    type="checkbox"
                    checked={update.has(l.id)}
                    onChange={(e) =>
                      setUpdate((u) => {
                        const next = new Set(u);
                        if (e.target.checked) next.add(l.id);
                        else next.delete(l.id);
                        return next;
                      })
                    }
                  />
                  Mettre à jour le coût de l&apos;article (
                  {formatCents(l.product_cost_cents)} →{" "}
                  {formatCents(l.unit_cost_cents)})
                </label>
              )}
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Retour
          </Button>
          <Button type="submit" busy={save.busy}>
            Enregistrer la réception
          </Button>
        </div>
      </form>
    </Modal>
  );
}

/** « Corriger » a line's received quantity (a typing error): the stock follows. */
export function CorrectReceivedForm({
  order,
  line,
  onDone,
  onCancel,
}: {
  order: CrmOrder;
  line: CrmOrderLine;
  onDone: (order: CrmOrder) => void;
  onCancel: () => void;
}) {
  const [value, setValue] = useState(qtyField(line.received_qty));
  const save = useAction();
  const id = `correct-${line.id}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const q = qtyInput(value);
    if (q === null || q === "invalid") {
      save.setError("Écrivez la quantité vraiment reçue, par exemple 4.");
      return;
    }
    const res = await save.run(() =>
      api<CrmOrder>(`/crm/orders/${order.id}/lines/${line.id}/received`, {
        method: "PUT",
        json: { received_qty: q },
      }),
    );
    if (res) onDone(res);
  }

  return (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <Field label={`Reçu en tout (${line.unit})`} htmlFor={id}>
        <Input
          id={id}
          inputMode="decimal"
          className="w-28"
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
      </Field>
      <Button type="submit" variant="secondary" busy={save.busy}>
        Corriger
      </Button>
      <Button type="button" variant="ghost" onClick={onCancel}>
        Annuler
      </Button>
    </form>
  );
}

/** « Envoyer par e-mail »: the e-mail proposed to the supplier, changed by the user, sent only
 * on their click, the PDF joined. */
export function OrderMailWindow({
  order,
  onDone,
  onClose,
}: {
  order: CrmOrder;
  onDone: (order: CrmOrder) => void;
  onClose: () => void;
}) {
  const draft = useApi<InvoiceEmail>(`/crm/orders/${order.id}/email`);
  const [to, setTo] = useState<string | null>(null);
  const [subject, setSubject] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const send = useAction();
  const d = draft.data;
  const toValue = to ?? d?.to ?? "";
  const subjectValue = subject ?? d?.subject ?? "";
  const messageValue = message ?? d?.message ?? "";

  async function submit(e: FormEvent) {
    e.preventDefault();
    const res = await send.run(() =>
      api<CrmOrder>(`/crm/orders/${order.id}/send`, {
        json: {
          to: toValue.trim(),
          subject: subjectValue.trim(),
          message: messageValue.trim(),
        },
      }),
    );
    if (res) {
      onDone(res);
      onClose();
    }
  }

  return (
    <Modal id="order-mail" title="Envoyer par e-mail" onClose={onClose}>
      {draft.error && <Alert tone="danger">{draft.error}</Alert>}
      {!d ? (
        <p className="text-sm text-slate-600">Préparation de l&apos;e-mail…</p>
      ) : (
        <form onSubmit={submit} noValidate className="space-y-4">
          <Field label="À" htmlFor="order-mail-to">
            <Input
              id="order-mail-to"
              type="email"
              value={toValue}
              onChange={(e) => setTo(e.target.value)}
            />
          </Field>
          <Field label="Objet" htmlFor="order-mail-subject">
            <Input
              id="order-mail-subject"
              value={subjectValue}
              maxLength={200}
              onChange={(e) => setSubject(e.target.value)}
            />
          </Field>
          <Field label="Message" htmlFor="order-mail-message">
            <Textarea
              id="order-mail-message"
              rows={9}
              maxLength={5000}
              value={messageValue}
              onChange={(e) => setMessage(e.target.value)}
            />
          </Field>
          <p className="text-xs text-slate-600">
            Le bon de commande (PDF) est joint. Vous recevez une copie.
          </p>
          {send.error && <Alert tone="danger">{send.error}</Alert>}
          <div className="flex flex-wrap justify-end gap-2">
            <Button type="button" variant="ghost" onClick={onClose}>
              Retour
            </Button>
            <Button
              type="submit"
              busy={send.busy}
              disabled={!toValue.trim() || !subjectValue.trim()}
            >
              Envoyer
            </Button>
          </div>
        </form>
      )}
    </Modal>
  );
}
