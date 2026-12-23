"use client";

import { type FormEvent, useState } from "react";

import { Alert, Button, Field, Input, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import type { CrmSupplier } from "@/lib/types";

/** A supplier: name, contact, e-mail (where the orders go), phone, usual delivery delay. */
export function SupplierForm({
  supplier,
  onSaved,
  onCancel,
}: {
  supplier?: CrmSupplier;
  onSaved: (supplier: CrmSupplier) => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState(supplier?.name ?? "");
  const [contact, setContact] = useState(supplier?.contact_name ?? "");
  const [email, setEmail] = useState(supplier?.email ?? "");
  const [phone, setPhone] = useState(supplier?.phone ?? "");
  const [delay, setDelay] = useState(
    supplier?.delay_days != null ? String(supplier.delay_days) : "",
  );
  const [note, setNote] = useState(supplier?.note ?? "");
  const save = useAction();
  const id = supplier ? `supplier-${supplier.id}` : "supplier-new";

  async function submit(e: FormEvent) {
    e.preventDefault();
    const days = delay.trim() ? Number(delay.trim()) : null;
    if (days !== null && (!Number.isInteger(days) || days < 0 || days > 365)) {
      save.setError("Délai : un nombre de jours, par exemple 3.");
      return;
    }
    const json = {
      name,
      contact_name: contact,
      email,
      phone,
      delay_days: days,
      note,
    };
    const res = await save.run(() =>
      supplier
        ? api<CrmSupplier>(`/crm/suppliers/${supplier.id}`, {
            method: "PUT",
            json,
          })
        : api<CrmSupplier>("/crm/suppliers", { json }),
    );
    if (res) onSaved(res);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <div className="grid gap-4 @2xl/page:grid-cols-3">
        <Field label="Fournisseur" htmlFor={`${id}-name`}>
          <Input
            id={`${id}-name`}
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            maxLength={120}
            placeholder="Hygiène Pro"
          />
        </Field>
        <Field label="Contact" htmlFor={`${id}-contact`}>
          <Input
            id={`${id}-contact`}
            value={contact}
            onChange={(e) => setContact(e.target.value)}
            maxLength={120}
          />
        </Field>
        <Field
          label="E-mail des commandes"
          htmlFor={`${id}-email`}
          hint="Le bon de commande part à cette adresse, sur votre clic."
        >
          <Input
            id={`${id}-email`}
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </Field>
        <Field label="Téléphone" htmlFor={`${id}-phone`}>
          <Input
            id={`${id}-phone`}
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            maxLength={40}
          />
        </Field>
        <Field
          label="Délai de livraison (jours)"
          htmlFor={`${id}-delay`}
          hint="Propose la date souhaitée d'une commande."
        >
          <Input
            id={`${id}-delay`}
            inputMode="numeric"
            value={delay}
            onChange={(e) => setDelay(e.target.value)}
          />
        </Field>
      </div>
      <Field label="Note" htmlFor={`${id}-note`}>
        <Textarea
          id={`${id}-note`}
          rows={2}
          maxLength={2000}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </Field>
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
