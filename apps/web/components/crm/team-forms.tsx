"use client";

import { type FormEvent, useState } from "react";

import { Alert, Button, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { centsToInput, parseEuros } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { CrmAgent, CrmProduct } from "@/lib/types";

/** Add or change an agent: name, qualification, phone, own hourly cost (else the loaded cost). */
export function AgentForm({
  agent,
  onSaved,
  onCancel,
}: {
  agent?: CrmAgent;
  onSaved: (agent: CrmAgent) => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState(agent?.name ?? "");
  const [qualification, setQualification] = useState(
    agent?.qualification ?? "",
  );
  const [phone, setPhone] = useState(agent?.phone ?? "");
  const [cost, setCost] = useState(centsToInput(agent?.hourly_cost_cents));
  const save = useAction();
  const id = agent ? `agent-${agent.id}` : "agent-new";

  async function submit(e: FormEvent) {
    e.preventDefault();
    const cents = cost.trim() ? parseEuros(cost) : null;
    if (cost.trim() && (cents === null || cents <= 0)) {
      save.setError("Coût horaire : écrivez un montant, par exemple 22,50.");
      return;
    }
    const json = {
      name,
      qualification: qualification || null,
      phone: phone || null,
      hourly_cost_cents: cents,
    };
    const res = await save.run(() =>
      agent
        ? api<CrmAgent>(`/crm/agents/${agent.id}`, { method: "PUT", json })
        : api<CrmAgent>("/crm/agents", { json }),
    );
    if (res) onSaved(res);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <div className="grid gap-4 md:grid-cols-2">
        <Field label="Nom" htmlFor={`${id}-name`}>
          <Input
            id={`${id}-name`}
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            maxLength={120}
          />
        </Field>
        <Field label="Qualification" htmlFor={`${id}-qualification`}>
          <Input
            id={`${id}-qualification`}
            value={qualification}
            onChange={(e) => setQualification(e.target.value)}
            placeholder="Agent de propreté, chef d'équipe…"
            maxLength={120}
          />
        </Field>
        <Field
          label="Téléphone"
          htmlFor={`${id}-phone`}
          hint="Pour lui envoyer son lien par SMS."
        >
          <Input
            id={`${id}-phone`}
            type="tel"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            maxLength={40}
          />
        </Field>
        <Field
          label="Coût horaire chargé (€)"
          htmlFor={`${id}-cost`}
          hint="Vide : le coût chargé de Mes taux (Profil) sert au calcul de la marge."
        >
          <Input
            id={`${id}-cost`}
            inputMode="decimal"
            value={cost}
            onChange={(e) => setCost(e.target.value)}
            placeholder="22,50"
          />
        </Field>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" busy={save.busy}>
          Enregistrer
        </Button>
        <Button variant="ghost" onClick={onCancel} type="button">
          Annuler
        </Button>
      </div>
    </form>
  );
}

/** Add or change a product used on the visits: name, unit, unit cost and sale price (never
 * shown to agents). */
export function ProductForm({
  product,
  onSaved,
  onCancel,
}: {
  product?: CrmProduct;
  onSaved: (product: CrmProduct) => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState(product?.name ?? "");
  const [unit, setUnit] = useState(product?.unit ?? "");
  const [cost, setCost] = useState(centsToInput(product?.cost_cents));
  const [price, setPrice] = useState(centsToInput(product?.price_cents));
  const save = useAction();
  const id = product ? `product-${product.id}` : "product-new";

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
    const json = { name, unit, cost_cents: cents, price_cents: sale };
    const res = await save.run(() =>
      product
        ? api<CrmProduct>(`/crm/products/${product.id}`, {
            method: "PUT",
            json,
          })
        : api<CrmProduct>("/crm/products", { json }),
    );
    if (res) onSaved(res);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <div className="grid gap-4 md:grid-cols-4">
        <Field label="Produit" htmlFor={`${id}-name`}>
          <Input
            id={`${id}-name`}
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            maxLength={120}
            placeholder="Détergent sol 5 L"
          />
        </Field>
        <Field label="Unité" htmlFor={`${id}-unit`}>
          <Input
            id={`${id}-unit`}
            value={unit}
            onChange={(e) => setUnit(e.target.value)}
            required
            maxLength={30}
            placeholder="bidon, rouleau, L…"
          />
        </Field>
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
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" busy={save.busy}>
          Enregistrer
        </Button>
        <Button variant="ghost" onClick={onCancel} type="button">
          Annuler
        </Button>
      </div>
    </form>
  );
}
