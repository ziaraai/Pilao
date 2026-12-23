"use client";

import { useState, type FormEvent } from "react";

import { Alert, Button, Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { QUOTE_NUMBER_MAX, quoteNumberError } from "@/lib/consultation";
import {
  BILLING_LABELS,
  CONTRACT_STATUS_LABELS,
  PERIOD_OPTIONS,
} from "@/lib/crm";
import { centsToInput, parseEuros } from "@/lib/format";
import { VAT_OPTIONS } from "@/lib/invoices";
import { useAction, useApi } from "@/lib/hooks";
import type {
  Billing,
  ContractStatus,
  CrmClient,
  CrmClientItem,
  CrmContract,
  Period,
} from "@/lib/types";

/** Today in Paris, as an <input type="date"> value. */
function todayInput(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Paris" }).format(
    new Date(),
  );
}

/**
 * A maintenance contract (ADR-058): the client and its address, what is done and how often,
 * the price a year, the dates, tacit renewal and its notice.
 */
export function ContractForm({
  contract = null,
  clientId = "",
  onSaved,
  onCancel,
}: {
  contract?: CrmContract | null;
  clientId?: string;
  onSaved: (contract: CrmContract) => void;
  onCancel?: () => void;
}) {
  const [client, setClient] = useState(contract?.client_id ?? clientId);
  const [site, setSite] = useState(contract?.site_id ?? "");
  const [title, setTitle] = useState(contract?.title ?? "");
  const [count, setCount] = useState(
    contract?.frequency_count?.toString() ?? "",
  );
  const [period, setPeriod] = useState<Period | "">(
    contract?.frequency_period ?? "week",
  );
  const [note, setNote] = useState(contract?.frequency_note ?? "");
  const [price, setPrice] = useState(
    centsToInput(contract?.annual_price_cents),
  );
  const [billing, setBilling] = useState<Billing>(
    contract?.billing ?? "monthly",
  );
  const [starts, setStarts] = useState(contract?.starts_on ?? todayInput());
  const [ends, setEnds] = useState(contract?.ends_on ?? "");
  const [tacit, setTacit] = useState(contract?.tacit_renewal ?? true);
  const [notice, setNotice] = useState(String(contract?.notice_days ?? 90));
  const [status, setStatus] = useState<ContractStatus>(
    contract?.status ?? "active",
  );
  const [number, setNumber] = useState(contract?.number ?? "");
  const [notes, setNotes] = useState(contract?.notes ?? "");
  const [timing, setTiming] = useState<"end" | "start">(
    contract?.billing_timing ?? "end",
  );
  const [vat, setVat] = useState(contract?.vat_bp ?? 2000);
  const [engagement, setEngagement] = useState(
    contract?.engagement_number ?? "",
  );
  const [serviceCode, setServiceCode] = useState(contract?.service_code ?? "");
  const [bad, setBad] = useState<string | null>(null);
  const save = useAction();

  const clients = useApi<CrmClientItem[]>("/crm/clients");
  const chosen = useApi<CrmClient>(client ? `/crm/clients/${client}` : null);
  const sites = chosen.data?.id === client ? chosen.data.sites : [];
  const publicBuyer =
    chosen.data?.id === client && chosen.data.kind === "public";
  const options = [...(clients.data ?? [])];
  if (contract && !options.some((c) => c.id === contract.client_id))
    options.push({
      id: contract.client_id,
      name: contract.client_name,
    } as CrmClientItem);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!client) return setBad("Choisissez le client.");
    if (!title.trim()) return setBad("Écrivez ce que couvre le contrat.");
    const yearly = parseEuros(price);
    if (yearly === null)
      return setBad("Prix par an invalide (ex. : 14 400 ou 1 200,50).");
    const times = count.trim() === "" ? null : Number(count);
    if (times !== null && (!Number.isInteger(times) || times < 1))
      return setBad("Nombre de passages : un nombre entier, 1 ou plus.");
    const days = Number(notice);
    if (!Number.isInteger(days) || days < 0 || days > 365)
      return setBad("Préavis : un nombre de jours entre 0 et 365.");
    if (!starts) return setBad("Indiquez la date de début.");
    if (ends && ends < starts)
      return setBad("La fin du contrat est avant son début.");
    const numberError = quoteNumberError(number);
    if (numberError) return setBad(numberError);
    setBad(null);
    const json = {
      client_id: client,
      site_id: site || null,
      title: title.trim(),
      frequency_count: times,
      frequency_period: times === null ? null : period || null,
      frequency_note: note,
      annual_price_cents: yearly,
      billing,
      starts_on: starts,
      ends_on: ends || null,
      tacit_renewal: tacit,
      notice_days: days,
      status,
      number: contract ? number.trim() : number.trim() || null,
      notes,
      billing_timing: timing,
      vat_bp: vat,
      engagement_number: publicBuyer ? engagement : null,
      service_code: publicBuyer ? serviceCode : null,
    };
    const saved = await save.run(() =>
      contract
        ? api<CrmContract>(`/crm/contracts/${contract.id}`, {
            method: "PUT",
            json,
          })
        : api<CrmContract>("/crm/contracts", { json }),
    );
    if (saved) onSaved(saved);
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <div className="grid gap-4 @2xl/page:grid-cols-2">
        <Field label="Client" htmlFor="contract-client">
          <Select
            id="contract-client"
            value={client}
            onChange={(e) => {
              setClient(e.target.value);
              setSite("");
            }}
          >
            <option value="">Choisir le client…</option>
            {options.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Adresse d'intervention" htmlFor="contract-site">
          <Select
            id="contract-site"
            value={site}
            disabled={sites.length === 0}
            onChange={(e) => setSite(e.target.value)}
          >
            <option value="">Celle du client</option>
            {sites.map((s) => (
              <option key={s.id} value={s.id}>
                {[s.name, s.city].filter(Boolean).join(" — ")}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label="Prestation" htmlFor="contract-title">
        <Input
          id="contract-title"
          value={title}
          maxLength={300}
          placeholder="ex. Entretien des bureaux et des sanitaires"
          onChange={(e) => setTitle(e.target.value)}
        />
      </Field>
      <div className="grid gap-4 sm:grid-cols-[8rem_10rem_minmax(0,1fr)]">
        <Field label="Passages" htmlFor="contract-count">
          <Input
            id="contract-count"
            inputMode="numeric"
            placeholder="ex. 2"
            value={count}
            onChange={(e) => setCount(e.target.value)}
          />
        </Field>
        <Field label="Fréquence" htmlFor="contract-period">
          <Select
            id="contract-period"
            value={period}
            onChange={(e) => setPeriod(e.target.value as Period)}
          >
            {PERIOD_OPTIONS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Précision (facultatif)" htmlFor="contract-note">
          <Input
            id="contract-note"
            value={note}
            maxLength={200}
            placeholder="ex. le lundi et le jeudi, avant 8 h"
            onChange={(e) => setNote(e.target.value)}
          />
        </Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Prix par an (€ HT)" htmlFor="contract-price">
          <Input
            id="contract-price"
            inputMode="decimal"
            placeholder="ex. 14 400"
            value={price}
            onChange={(e) => setPrice(e.target.value)}
          />
        </Field>
        <Field label="Facturation" htmlFor="contract-billing">
          <Select
            id="contract-billing"
            value={billing}
            onChange={(e) => setBilling(e.target.value as Billing)}
          >
            {Object.entries(BILLING_LABELS).map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Facturer" htmlFor="contract-timing">
          <Select
            id="contract-timing"
            value={timing}
            onChange={(e) => setTiming(e.target.value as "end" | "start")}
          >
            <option value="end">En fin de période (terme échu)</option>
            <option value="start">En début de période (terme à échoir)</option>
          </Select>
        </Field>
        <Field label="Taux de TVA" htmlFor="contract-vat">
          <Select
            id="contract-vat"
            value={vat}
            onChange={(e) => setVat(Number(e.target.value))}
          >
            {VAT_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        </Field>
        {publicBuyer && (
          <>
            <Field
              label="N° d'engagement"
              htmlFor="contract-engagement"
              hint="Donné par l'acheteur public ; repris sur chaque facture."
            >
              <Input
                id="contract-engagement"
                value={engagement}
                onChange={(e) => setEngagement(e.target.value)}
              />
            </Field>
            <Field
              label="Code service (Chorus Pro)"
              htmlFor="contract-service"
              hint="Si l'acheteur en demande un."
            >
              <Input
                id="contract-service"
                value={serviceCode}
                onChange={(e) => setServiceCode(e.target.value)}
              />
            </Field>
          </>
        )}
        <Field label="Début" htmlFor="contract-starts">
          <Input
            id="contract-starts"
            type="date"
            value={starts}
            onChange={(e) => setStarts(e.target.value)}
          />
        </Field>
        <Field
          label="Échéance (facultatif)"
          htmlFor="contract-ends"
          hint="La fin de la période en cours. Vide : un contrat sans échéance, sans alerte de préavis."
        >
          <Input
            id="contract-ends"
            type="date"
            value={ends}
            onChange={(e) => setEnds(e.target.value)}
          />
        </Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex items-start gap-2 text-sm text-slate-800">
          <input
            type="checkbox"
            className="mt-1"
            checked={tacit}
            onChange={(e) => setTacit(e.target.checked)}
          />
          <span>
            Reconduction tacite
            <span className="block text-xs text-slate-500">
              Le contrat repart pour la même durée sauf résiliation avant le
              préavis.
            </span>
          </span>
        </label>
        <Field label="Préavis de résiliation (jours)" htmlFor="contract-notice">
          <Input
            id="contract-notice"
            inputMode="numeric"
            value={notice}
            onChange={(e) => setNotice(e.target.value)}
          />
        </Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="N° du contrat" htmlFor="contract-number">
          <Input
            id="contract-number"
            value={number}
            maxLength={QUOTE_NUMBER_MAX + 10}
            placeholder={contract?.proposed_number ?? "Proposé par Pilao"}
            onChange={(e) => setNumber(e.target.value)}
          />
        </Field>
        {contract && (
          <Field label="État" htmlFor="contract-status">
            <Select
              id="contract-status"
              value={status}
              onChange={(e) => setStatus(e.target.value as ContractStatus)}
            >
              {Object.entries(CONTRACT_STATUS_LABELS).map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
        )}
      </div>
      <Field label="Remarques" htmlFor="contract-notes">
        <Textarea
          id="contract-notes"
          rows={3}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
        />
      </Field>
      {bad && <p className="text-sm text-red-700">{bad}</p>}
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" busy={save.busy}>
          Enregistrer le contrat
        </Button>
        {onCancel && (
          <Button type="button" variant="ghost" onClick={onCancel}>
            Annuler
          </Button>
        )}
      </div>
    </form>
  );
}
