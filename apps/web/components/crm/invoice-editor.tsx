"use client";

import { useState, type FormEvent } from "react";

import { Alert, Button, Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { PRICE_UNITS } from "@/lib/consultation";
import { formatCents } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import {
  type InvoiceRow,
  VAT_OPTIONS,
  draftLinesOf,
  draftTotals,
  emptyInvoiceRow,
  invoiceRowErrors,
  lineTotal,
  linesFromRows,
  parseLinePrice,
  rowsFromLines,
  vatLabel,
} from "@/lib/invoices";
import type {
  BillingSettings,
  CrmClient,
  CrmClientItem,
  Invoice,
  Service,
} from "@/lib/types";

const MAX_LINES = 100;

/**
 * A draft invoice (ADR-060): the client, the object, the lines (a deduction is a negative
 * price, a line « sans prix » is shown in yellow), the totals per VAT rate as typed, then the
 * period, the note and what a public buyer asks for. Saving keeps a draft: issuing is apart.
 */
export function InvoiceEditor({
  invoice = null,
  clientId = "",
  onSaved,
}: {
  invoice?: Invoice | null;
  clientId?: string;
  onSaved: (invoice: Invoice) => void;
}) {
  const settings = useApi<BillingSettings>("/crm/billing-settings");
  const defaultVat = settings.data?.vat_regime === "franchise" ? 0 : 2000;
  const [client, setClient] = useState(invoice?.client_id ?? clientId);
  const [site, setSite] = useState(invoice?.site_id ?? "");
  const [title, setTitle] = useState(invoice?.title ?? "");
  const [rows, setRows] = useState<InvoiceRow[]>(() =>
    invoice?.lines.length ? rowsFromLines(invoice.lines) : [],
  );
  const [start, setStart] = useState(invoice?.period_start ?? "");
  const [end, setEnd] = useState(invoice?.period_end ?? "");
  const [note, setNote] = useState(invoice?.note ?? "");
  const [engagement, setEngagement] = useState(
    invoice?.engagement_number ?? "",
  );
  const [service, setService] = useState(invoice?.service_code ?? "");
  const [reverse, setReverse] = useState(invoice?.reverse_charge ?? false);
  const [bad, setBad] = useState<string | null>(null);
  const save = useAction();

  const clients = useApi<CrmClientItem[]>("/crm/clients");
  const chosen = useApi<CrmClient>(client ? `/crm/clients/${client}` : null);
  const services = useApi<Service[]>("/profile/services");
  const sites = chosen.data?.id === client ? chosen.data.sites : [];
  const publicBuyer =
    chosen.data?.id === client
      ? chosen.data.kind === "public"
      : invoice?.client_kind === "public";
  const options = [...(clients.data ?? [])];
  if (invoice?.client_id && !options.some((c) => c.id === invoice.client_id))
    options.push({
      id: invoice.client_id,
      name: invoice.client_name || "Client archivé",
    } as CrmClientItem);

  // the first line takes the VAT of the settings once they are read
  const shown = rows.length ? rows : [emptyInvoiceRow(defaultVat)];
  const errors = invoiceRowErrors(shown);
  // the server puts no VAT under the franchise or a reverse charge: the screen neither
  const noVat = settings.data?.vat_regime === "franchise" || reverse;
  const totals = draftTotals(
    draftLinesOf(shown).map((l) => (noVat ? { ...l, vat_bp: 0 } : l)),
  );
  const set = (i: number, patch: Partial<InvoiceRow>) =>
    setRows(shown.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!client) return setBad("Choisissez le client.");
    if (!title.trim()) return setBad("Écrivez l'objet de la facture.");
    if (Object.keys(errors).length)
      return setBad("Corrigez les lignes signalées en rouge.");
    if (Boolean(start) !== Boolean(end))
      return setBad("La période a un début et une fin.");
    if (start && end && end < start)
      return setBad("La fin de la période est avant son début.");
    setBad(null);
    const json = {
      client_id: client,
      site_id: site || null,
      title: title.trim(),
      lines: linesFromRows(shown),
      period_start: start || null,
      period_end: end || null,
      note: note.trim() || null,
      engagement_number: engagement.trim() || null,
      service_code: service.trim() || null,
      reverse_charge: reverse,
    };
    const saved = await save.run(() =>
      invoice
        ? api<Invoice>(`/crm/invoices/${invoice.id}`, { method: "PUT", json })
        : api<Invoice>("/crm/invoices", { json }),
    );
    if (saved) onSaved(saved);
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <div className="grid gap-4 @2xl/page:grid-cols-2">
        <Field label="Client" htmlFor="invoice-client">
          <Select
            id="invoice-client"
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
        <Field label="Adresse d'intervention" htmlFor="invoice-site">
          <Select
            id="invoice-site"
            value={site}
            disabled={sites.length === 0}
            onChange={(e) => setSite(e.target.value)}
          >
            <option value="">Aucune</option>
            {sites.map((s) => (
              <option key={s.id} value={s.id}>
                {[s.name, s.city].filter(Boolean).join(" — ")}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label="Objet de la facture" htmlFor="invoice-title">
        <Input
          id="invoice-title"
          value={title}
          maxLength={300}
          placeholder="ex. Nettoyage de fin de chantier"
          onChange={(e) => setTitle(e.target.value)}
        />
      </Field>

      <section className="space-y-2" aria-labelledby="invoice-lines-title">
        <h3
          id="invoice-lines-title"
          className="text-sm font-semibold text-slate-900"
        >
          Lignes de la facture
        </h3>
        <p className="text-xs text-slate-600">
          Un prix négatif est une déduction (un acompte déjà facturé, une
          remise). Une ligne en jaune n&apos;a pas de prix : écrivez-le.
          {settings.data?.vat_regime === "franchise" &&
            " Franchise en base de TVA : pas de TVA sur vos factures."}
        </p>
        <datalist id="invoice-units">
          {PRICE_UNITS.map((u) => (
            <option key={u} value={u} />
          ))}
        </datalist>
        <ul className="space-y-2">
          {shown.map((r, i) => (
            <li
              key={i}
              className={`rounded-md p-3 ring-1 ring-inset ${r.flag === "no_price" ? "bg-amber-50 ring-amber-300" : "bg-slate-50 ring-slate-200"}`}
            >
              <div className="grid gap-2 @2xl/page:grid-cols-[minmax(0,1fr)_7rem_6rem_8rem_6rem]">
                <Input
                  aria-label={`Désignation de la ligne ${i + 1}`}
                  value={r.label}
                  maxLength={300}
                  onChange={(e) => set(i, { label: e.target.value })}
                />
                <Input
                  aria-label={`Unité de la ligne ${i + 1}`}
                  list="invoice-units"
                  value={r.unit}
                  maxLength={30}
                  onChange={(e) => set(i, { unit: e.target.value })}
                />
                <Input
                  aria-label={`Quantité de la ligne ${i + 1}`}
                  inputMode="decimal"
                  value={r.quantity}
                  onChange={(e) => set(i, { quantity: e.target.value })}
                />
                <Input
                  aria-label={`Prix unitaire HT de la ligne ${i + 1}`}
                  inputMode="decimal"
                  value={r.price}
                  placeholder="€ HT"
                  onChange={(e) =>
                    set(i, {
                      price: e.target.value,
                      // a price typed: the line is no longer « sans prix »
                      flag: e.target.value.trim() ? null : r.flag,
                    })
                  }
                />
                <Select
                  aria-label={`TVA de la ligne ${i + 1}`}
                  value={noVat ? 0 : r.vat_bp}
                  disabled={noVat}
                  onChange={(e) => set(i, { vat_bp: Number(e.target.value) })}
                >
                  {VAT_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </Select>
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-slate-700">
                <span>
                  Total :{" "}
                  <strong>
                    {formatCents(
                      lineTotal(r.quantity, parseLinePrice(r.price) ?? 0),
                    )}{" "}
                    HT
                  </strong>
                </span>
                {r.flag === "no_price" && (
                  <span className="font-semibold text-amber-800">
                    Sans prix
                  </span>
                )}
                {shown.length > 1 && (
                  <button
                    type="button"
                    className="text-red-700 underline"
                    aria-label={`Retirer la ligne ${i + 1}`}
                    onClick={() => setRows(shown.filter((_, j) => j !== i))}
                  >
                    Retirer
                  </button>
                )}
                {errors[i] && <span className="text-red-700">{errors[i]}</span>}
              </div>
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="secondary"
            disabled={shown.length >= MAX_LINES}
            onClick={() => setRows([...shown, emptyInvoiceRow(defaultVat)])}
          >
            Ajouter une ligne
          </Button>
          {(services.data?.length ?? 0) > 0 && (
            <Select
              aria-label="Reprendre de ma liste de prix"
              value=""
              className="max-w-xs"
              disabled={shown.length >= MAX_LINES}
              onChange={(e) => {
                const s = services.data?.find((x) => x.id === e.target.value);
                if (!s) return;
                const row = {
                  ...emptyInvoiceRow(defaultVat),
                  label: s.name,
                  unit: s.unit,
                  price: (s.price_cents / 100).toString().replace(".", ","),
                };
                // the empty first line is replaced, not kept above
                const blank =
                  shown.length === 1 &&
                  !shown[0].label.trim() &&
                  !shown[0].price.trim();
                setRows(blank ? [row] : [...shown, row]);
              }}
            >
              <option value="">Reprendre de ma liste de prix…</option>
              {services.data?.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.unit}, {formatCents(s.price_cents)})
                </option>
              ))}
            </Select>
          )}
        </div>
      </section>

      <dl className="ml-auto grid max-w-sm grid-cols-[1fr_auto] gap-x-6 gap-y-1 rounded-md bg-slate-50 p-4 text-sm ring-1 ring-inset ring-slate-200">
        <dt className="text-slate-600">Total HT</dt>
        <dd className="text-right font-semibold">{formatCents(totals.ht)}</dd>
        {totals.vat.map((row) => (
          <div key={row.rate} className="contents">
            <dt className="text-slate-600">
              TVA {vatLabel(row.rate)}
              {totals.vat.length > 1 && (
                <span className="text-xs"> sur {formatCents(row.base)}</span>
              )}
            </dt>
            <dd className="text-right">{formatCents(row.vat)}</dd>
          </div>
        ))}
        <dt className="font-semibold text-slate-900">Total TTC</dt>
        <dd className="text-right font-bold">{formatCents(totals.ttc)}</dd>
      </dl>

      <div className="grid gap-4 sm:grid-cols-2">
        <Field
          label="Période facturée : début (facultatif)"
          htmlFor="invoice-start"
        >
          <Input
            id="invoice-start"
            type="date"
            value={start}
            onChange={(e) => setStart(e.target.value)}
          />
        </Field>
        <Field label="Fin de la période" htmlFor="invoice-end">
          <Input
            id="invoice-end"
            type="date"
            value={end}
            onChange={(e) => setEnd(e.target.value)}
          />
        </Field>
      </div>
      {(publicBuyer || engagement || service) && (
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="N° d'engagement"
            htmlFor="invoice-engagement"
            hint="Donné par l'acheteur public (bon de commande)."
          >
            <Input
              id="invoice-engagement"
              value={engagement}
              maxLength={200}
              onChange={(e) => setEngagement(e.target.value)}
            />
          </Field>
          <Field label="Code service (Chorus Pro)" htmlFor="invoice-service">
            <Input
              id="invoice-service"
              value={service}
              maxLength={100}
              onChange={(e) => setService(e.target.value)}
            />
          </Field>
        </div>
      )}
      <Field label="Note sur la facture (facultatif)" htmlFor="invoice-note">
        <Textarea
          id="invoice-note"
          rows={3}
          maxLength={2000}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </Field>
      <label className="flex items-start gap-2 text-sm text-slate-800">
        <input
          type="checkbox"
          className="mt-1"
          checked={reverse}
          onChange={(e) => setReverse(e.target.checked)}
        />
        <span>
          Autoliquidation (sous-traitance BTP)
          <span className="block text-xs text-slate-600">
            La TVA est due par le client : la facture porte la mention «
            Autoliquidation » et aucune TVA.
          </span>
        </span>
      </label>
      {bad && <p className="text-sm text-red-700">{bad}</p>}
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <Button type="submit" busy={save.busy}>
        Enregistrer le brouillon
      </Button>
    </form>
  );
}
