"use client";

import { useState, type FormEvent } from "react";

import { AddedLines } from "@/components/dossier/added-lines";
import { GlobalPriceBox, VAT_RATES } from "@/components/dossier/quote";
import { Alert, Button, Field, Input, Select } from "@/components/ui";
import { api } from "@/lib/api";
import {
  type AddedRow,
  QUOTE_NUMBER_MAX,
  addedFromRows,
  emptyRow,
  linesProblem,
  quoteNumberError,
  rowsFromAdded,
  vatLabel,
} from "@/lib/consultation";
import { parisToday } from "@/lib/crm-execution";
import { useAction, useApi } from "@/lib/hooks";
import { parsePercent, percentInput } from "@/lib/invoices";
import type {
  CrmClient,
  CrmClientItem,
  CrmQuote,
  DocumentSettings,
  Rates,
} from "@/lib/types";

/**
 * A quote made in the CRM (ADR-058): a client and its address, an object, the lines with
 * their cost (for the margin, never on the document), then « Enregistrer et préparer le
 * document » (the same Word and PDF as a consultation's quote).
 */
export function QuoteEditor({
  quote = null,
  clientId = "",
  onSaved,
}: {
  quote?: CrmQuote | null;
  clientId?: string;
  onSaved: (quote: CrmQuote) => void;
}) {
  const [client, setClient] = useState(quote?.client_id ?? clientId);
  const [site, setSite] = useState(quote?.site_id ?? "");
  const [title, setTitle] = useState(quote?.title ?? "");
  const [rows, setRows] = useState<AddedRow[]>(() =>
    quote?.added_lines?.length
      ? rowsFromAdded(quote.added_lines)
      : [emptyRow()],
  );
  const [global, setGlobal] = useState(quote?.global_price ?? false);
  // a new quote starts with the company's own values (ADR-090), until one is typed
  const settings = useApi<DocumentSettings>(
    quote ? null : "/document-settings",
  );
  const starts = settings.data;
  const [validityTyped, setValidity] = useState<string | null>(null);
  const [vatChosen, setVat] = useState<number | null>(null);
  const [depositTyped, setDeposit] = useState<string | null>(null);
  const validity =
    validityTyped ??
    String(quote?.validity_days ?? starts?.quote_validity_days ?? 30);
  const vat =
    vatChosen ??
    quote?.vat_bp ??
    (starts?.vat_regime === "franchise" ? 0 : starts?.quote_vat_bp) ??
    2000;
  const deposit =
    depositTyped ??
    percentInput(quote?.deposit_bp ?? starts?.quote_deposit_bp ?? 0);
  const [number, setNumber] = useState(quote?.number ?? "");
  const imported = Boolean(quote?.source_file_id); // made before Pilao: its own date
  const [dated, setDated] = useState(quote?.issued_on ?? "");
  const [bad, setBad] = useState<string | null>(null);
  const save = useAction();

  const clients = useApi<CrmClientItem[]>("/crm/clients");
  const chosen = useApi<CrmClient>(client ? `/crm/clients/${client}` : null);
  const rates = useApi<Rates>("/profile/rates");
  const sites = chosen.data?.id === client ? chosen.data.sites : [];
  // an archived client keeps its quotes: it stays in the list of this one
  const options = [...(clients.data ?? [])];
  if (quote?.client_id && !options.some((c) => c.id === quote.client_id))
    options.push({
      id: quote.client_id,
      name: quote.client_name ?? "Client archivé",
    } as CrmClientItem);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!client) return setBad("Choisissez le client.");
    if (!title.trim()) return setBad("Écrivez l'objet du devis.");
    const days = Number(validity);
    if (!Number.isInteger(days) || days < 1 || days > 365)
      return setBad("Validité : un nombre de jours entre 1 et 365.");
    const depositBp = parsePercent(deposit);
    if (depositBp === null || depositBp > 10_000)
      return setBad("Acompte : un pourcentage de 0 à 100.");
    if (imported && !dated) return setBad("Indiquez la date du devis.");
    const numberError = quoteNumberError(number);
    if (numberError) return setBad(numberError);
    const linesError = linesProblem(rows);
    if (linesError) return setBad(linesError);
    setBad(null);
    const json = {
      client_id: client,
      site_id: site || null,
      title: title.trim(),
      lines: addedFromRows(rows),
      validity_days: days,
      vat_bp: vat,
      deposit_bp: depositBp,
      global_price: global,
      ...(imported ? { dated_on: dated } : {}),
      // new: empty takes the number proposed; changed: empty goes back to the series
      number: quote ? number.trim() : number.trim() || null,
    };
    const saved = await save.run(() =>
      quote
        ? api<CrmQuote>(`/crm/quotes/${quote.id}`, { method: "PUT", json })
        : api<CrmQuote>("/crm/quotes", { json }),
    );
    if (saved) onSaved(saved);
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <div className="grid gap-4 @2xl/page:grid-cols-2">
        <Field label="Client" htmlFor="quote-client">
          <Select
            id="quote-client"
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
        <Field
          label="Adresse d'intervention"
          htmlFor="quote-site"
          hint={
            client && sites.length === 0
              ? "Aucune adresse enregistrée pour ce client : ajoutez-la sur sa fiche."
              : undefined
          }
        >
          <Select
            id="quote-site"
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
      <Field label="Objet du devis" htmlFor="quote-title">
        <Input
          id="quote-title"
          value={title}
          maxLength={300}
          placeholder="ex. Entretien des bureaux, 2 passages par semaine"
          onChange={(e) => setTitle(e.target.value)}
        />
      </Field>
      <AddedLines
        rows={rows}
        onChange={setRows}
        lumpSum
        withCost
        hourlyRateCents={rates.data?.hourly_rate_cents ?? null}
      />
      <p className="text-xs text-slate-600">
        La colonne « coût » sert à calculer votre marge : elle n&apos;apparaît
        jamais sur le devis. Une ligne en heures prend le coût horaire chargé de
        votre profil si vous la laissez vide.
      </p>
      <GlobalPriceBox checked={global} onChange={setGlobal} />
      <div className="flex flex-wrap gap-3">
        <Field label="N° du devis" htmlFor="quote-number">
          <Input
            id="quote-number"
            value={number}
            maxLength={QUOTE_NUMBER_MAX + 10}
            placeholder={
              quote
                ? (quote.proposed_number ?? "Le suivant de la série")
                : (starts?.quote.next_number ?? "Le suivant de la série")
            }
            onChange={(e) => setNumber(e.target.value)}
          />
        </Field>
        {imported && (
          <Field label="Date du devis" htmlFor="quote-dated">
            <Input
              id="quote-dated"
              type="date"
              value={dated}
              max={parisToday()}
              onChange={(e) => setDated(e.target.value)}
            />
          </Field>
        )}
        <Field label="Validité (jours)" htmlFor="quote-validity">
          <Input
            id="quote-validity"
            inputMode="numeric"
            value={validity}
            onChange={(e) => setValidity(e.target.value)}
          />
        </Field>
        <Field label="TVA" htmlFor="quote-vat">
          <Select
            id="quote-vat"
            value={vat}
            onChange={(e) => setVat(Number(e.target.value))}
          >
            {[...new Set([...VAT_RATES, vat])].map((bp) => (
              <option key={bp} value={bp}>
                {vatLabel(bp)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Acompte à la commande (%)" htmlFor="quote-deposit">
          <Input
            id="quote-deposit"
            inputMode="decimal"
            value={deposit}
            placeholder="aucun"
            onChange={(e) => setDeposit(e.target.value)}
          />
        </Field>
      </div>
      {bad && <p className="text-sm text-red-700">{bad}</p>}
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <Button type="submit" busy={save.busy}>
        Enregistrer et préparer le document
      </Button>
    </form>
  );
}
