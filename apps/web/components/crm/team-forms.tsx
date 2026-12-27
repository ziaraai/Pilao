"use client";

import { type FormEvent, useState } from "react";

import { useSeesPrices } from "@/components/prices-only";
import { Alert, Button, Field, Input, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { centsToInput, parseEuros } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import { CONTRACT_TYPES } from "@/lib/labels";
import type { ContractType, CrmAgent } from "@/lib/types";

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
  const [contract, setContract] = useState<ContractType | "">(
    agent?.contract_type ?? "",
  );
  const [phone, setPhone] = useState(agent?.phone ?? "");
  const [cost, setCost] = useState(centsToInput(agent?.hourly_cost_cents));
  const save = useAction();
  const seesPrices = useSeesPrices(); // without them, the server keeps the cost as it was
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
      contract_type: contract || null,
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
      <div className="grid gap-4 @2xl/page:grid-cols-2">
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
        <Field label="Contrat" htmlFor={`${id}-contract`}>
          <Select
            id={`${id}-contract`}
            value={contract}
            onChange={(e) => setContract(e.target.value as ContractType | "")}
          >
            <option value="">Non précisé</option>
            {Object.entries(CONTRACT_TYPES).map(([k, words]) => (
              <option key={k} value={k}>
                {words}
              </option>
            ))}
          </Select>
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
        {seesPrices && (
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
        )}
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
