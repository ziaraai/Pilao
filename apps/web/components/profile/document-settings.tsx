"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import { VAT_RATES } from "@/components/dossier/quote";
import { BillingSettingsCard } from "@/components/profile/billing-settings";
import { MailboxCard } from "@/components/profile/mailbox-card";
import {
  Alert,
  Button,
  Card,
  Field,
  Input,
  Loading,
  Select,
  Textarea,
} from "@/components/ui";
import { api, apiBlob } from "@/lib/api";
import { vatLabel } from "@/lib/consultation";
import { parisToday } from "@/lib/crm-execution";
import {
  counter,
  formKey,
  NUMBER_FORMS,
  prefixProblem,
  SERIES,
  TEMPLATES,
  writeNumber,
} from "@/lib/document-settings";
import { useAction, useApi } from "@/lib/hooks";
import { parsePercent, percentInput } from "@/lib/invoices";
import type { DocumentSettings, SeriesKey } from "@/lib/types";

/**
 * « Devis et factures » (ADR-090): the template, the numbers and the starting values of the
 * company's documents, then the mentions of its invoices and the mailbox they leave by (CRM). Shown in the CRM (« Réglages »)
 * and in the Profile.
 */
export function DocumentSettingsCards({ crm }: { crm: boolean }) {
  const settings = useApi<DocumentSettings>("/document-settings");
  return (
    <div className="space-y-6">
      {settings.error && <Alert tone="danger">{settings.error}</Alert>}
      {!settings.data && !settings.error && <Loading />}
      {settings.data && (
        <DocumentSettingsForm
          settings={settings.data}
          onSaved={settings.setData}
        />
      )}
      {crm && <BillingSettingsCard />}
      {crm && <MailboxCard />}
    </div>
  );
}

type Numbers = Record<SeriesKey, { prefix: string; next: string }>;

function numbersOf(settings: DocumentSettings): Numbers {
  const of = (key: SeriesKey) => ({ prefix: settings[key].prefix, next: "" });
  return {
    quote: of("quote"),
    invoice: of("invoice"),
    credit: of("credit"),
    order: of("order"),
    contract: of("contract"),
  };
}

function DocumentSettingsForm({
  settings,
  onSaved,
}: {
  settings: DocumentSettings;
  onSaved: (settings: DocumentSettings) => void;
}) {
  const [template, setTemplate] = useState(settings.template);
  const [lineNumbers, setLineNumbers] = useState(settings.line_numbers);
  const [sectionTotals, setSectionTotals] = useState(settings.section_totals);
  const [form, setForm] = useState({
    number_year: settings.number_year,
    number_digits: settings.number_digits,
    number_separator: settings.number_separator,
  });
  const [numbers, setNumbers] = useState<Numbers>(() => numbersOf(settings));
  const [validity, setValidity] = useState(
    String(settings.quote_validity_days),
  );
  const [vat, setVat] = useState(settings.quote_vat_bp);
  const [deposit, setDeposit] = useState(
    percentInput(settings.quote_deposit_bp),
  );
  const [terms, setTerms] = useState(settings.quote_terms ?? "");
  const [methods, setMethods] = useState(settings.payment_methods ?? "");
  const [bad, setBad] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const save = useAction();
  const year = Number(parisToday().slice(0, 4));
  const franchise = settings.vat_regime === "franchise";

  function change(key: SeriesKey, part: "prefix" | "next", value: string) {
    setNumbers({ ...numbers, [key]: { ...numbers[key], [part]: value } });
  }

  /** What is sent, or the first thing to correct. */
  function read(): { json: object } | { problem: string } {
    const series: Record<string, { prefix: string; next: number | null }> = {};
    for (const { key, label } of SERIES) {
      const { prefix, next } = numbers[key];
      const problem = prefixProblem(prefix, form);
      if (problem) return { problem: `${label} : ${problem}` };
      if (next.trim() && counter(next) === null)
        return {
          problem: `${label} : le premier numéro est un nombre entier, par exemple 118.`,
        };
      series[key] = {
        prefix: prefix.trim().toUpperCase(),
        next: counter(next),
      };
    }
    const days = Number(validity);
    if (!Number.isInteger(days) || days < 1 || days > 365)
      return { problem: "Validité : un nombre de jours entre 1 et 365." };
    const depositBp = parsePercent(deposit);
    if (depositBp === null || depositBp > 10_000)
      return { problem: "Acompte : un pourcentage de 0 à 100." };
    return {
      json: {
        template,
        line_numbers: lineNumbers,
        section_totals: sectionTotals,
        ...form,
        ...series,
        quote_validity_days: days,
        quote_vat_bp: vat,
        quote_deposit_bp: depositBp,
        quote_terms: terms,
        payment_methods: methods,
      },
    };
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSaved(false);
    const asked = read();
    if ("problem" in asked) return setBad(asked.problem);
    setBad(null);
    const next = await save.run(() =>
      api<DocumentSettings>("/document-settings", {
        method: "PUT",
        json: asked.json,
      }),
    );
    if (!next) return;
    setNumbers(numbersOf(next));
    setSaved(true);
    onSaved(next);
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-6">
      <Card title="Modèle" color="brand" icon="quotes">
        <fieldset>
          <legend className="text-sm text-slate-700">
            Le même modèle habille vos devis, factures, avoirs et bons de
            commande. Un document déjà envoyé ne change pas.
          </legend>
          <div className="mt-4 grid gap-4 @xl/page:grid-cols-3">
            {TEMPLATES.map((t) => (
              <label
                key={t.key}
                className={`block cursor-pointer rounded-lg border-2 p-3 focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-brand-navy ${
                  template === t.key
                    ? "border-brand-navy bg-slate-50"
                    : "border-slate-200 hover:border-slate-400"
                }`}
              >
                {/* eslint-disable-next-line @next/next/no-img-element -- made by Pilao, already small */}
                <img
                  src={`/modeles/${t.key}.webp`}
                  alt=""
                  width={620}
                  height={877}
                  className="h-auto w-full rounded border border-slate-200 bg-white"
                />
                <span className="mt-3 flex items-start gap-2">
                  <input
                    type="radio"
                    name="document-template"
                    className="mt-1"
                    checked={template === t.key}
                    onChange={() => setTemplate(t.key)}
                  />
                  <span className="text-sm">
                    <span className="font-semibold text-slate-900">
                      {t.label}
                    </span>
                    <span className="block text-xs text-slate-600">
                      {t.text}
                    </span>
                  </span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>
        <div className="mt-4 space-y-2 text-sm text-slate-800">
          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              className="mt-1"
              checked={lineNumbers}
              onChange={(e) => setLineNumbers(e.target.checked)}
            />
            <span>Numéroter les lignes (1.1, 1.2, 2.1…)</span>
          </label>
          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              className="mt-1"
              checked={sectionTotals}
              onChange={(e) => setSectionTotals(e.target.checked)}
            />
            <span>Afficher un sous-total par rubrique</span>
          </label>
        </div>
        {(!settings.has_logo || !settings.brand_color) && (
          <p className="mt-3 text-sm text-slate-700">
            {settings.has_logo
              ? "Aucune couleur choisie"
              : settings.brand_color
                ? "Aucun logo"
                : "Ni logo ni couleur"}{" "}
            pour l&apos;instant :{" "}
            <Link
              href="/profil?onglet=identite"
              className="font-semibold text-brand-navy underline"
            >
              à ajouter dans l&apos;identité de l&apos;entreprise
            </Link>
            .
          </p>
        )}
        <Preview read={read} onBad={setBad} />
      </Card>

      <Card title="Numéros" color="brand" icon="settings">
        <div className="grid gap-4 @xl/page:grid-cols-2">
          <Field label="Écriture des numéros" htmlFor="number-form">
            <Select
              id="number-form"
              value={formKey(form)}
              onChange={(e) => {
                const found = NUMBER_FORMS.find(
                  (f) => formKey(f) === e.target.value,
                );
                if (found)
                  setForm({ ...found, number_digits: form.number_digits });
              }}
            >
              {NUMBER_FORMS.map((f) => (
                <option key={formKey(f)} value={formKey(f)}>
                  {writeNumber(
                    { ...f, number_digits: form.number_digits },
                    numbers.invoice.prefix.trim().toUpperCase() || "F",
                    year,
                    1,
                  )}
                  {f.number_year === "none"
                    ? " (sans l'année)"
                    : " (repart à 1 chaque année)"}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Nombre de chiffres" htmlFor="number-digits">
            <Select
              id="number-digits"
              value={form.number_digits}
              onChange={(e) =>
                setForm({ ...form, number_digits: Number(e.target.value) })
              }
            >
              {[3, 4, 5, 6, 7, 8].map((n) => (
                <option key={n} value={n}>
                  {n} ({"1".padStart(n, "0")})
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <ul className="mt-5 divide-y divide-slate-200">
          {SERIES.map(({ key, label, next }) => (
            <SeriesRow
              key={key}
              label={label}
              nextLabel={next}
              id={`number-${key}`}
              prefix={numbers[key].prefix}
              typed={numbers[key].next}
              server={settings[key]}
              preview={
                settings[key].follows &&
                !numbers[key].next.trim() &&
                numbers[key].prefix.trim().toUpperCase() ===
                  settings[key].prefix
                  ? settings[key].next_number
                  : writeNumber(
                      form,
                      numbers[key].prefix.trim().toUpperCase(),
                      year,
                      counter(numbers[key].next) ?? settings[key].next,
                    )
              }
              onPrefix={(v) => change(key, "prefix", v)}
              onNext={(v) => change(key, "next", v)}
            />
          ))}
        </ul>
        <p className="mt-3 text-xs text-slate-600">
          Les factures se suivent sans trou et ne reviennent jamais en arrière :
          changez leur préfixe ou leur écriture de préférence au 1er janvier.
          Les documents déjà faits gardent leur numéro.
        </p>
      </Card>

      <Card title="Un nouveau devis commence avec" color="brand" icon="quotes">
        <div className="grid gap-4 @xl/page:grid-cols-3">
          <Field label="Validité (jours)" htmlFor="start-validity">
            <Input
              id="start-validity"
              inputMode="numeric"
              value={validity}
              onChange={(e) => setValidity(e.target.value)}
            />
          </Field>
          <Field
            label="TVA"
            htmlFor="start-vat"
            hint={
              franchise
                ? "Franchise en base : vos devis sont sans TVA."
                : undefined
            }
          >
            <Select
              id="start-vat"
              value={franchise ? 0 : vat}
              disabled={franchise}
              onChange={(e) => setVat(Number(e.target.value))}
            >
              {[...new Set([...VAT_RATES, franchise ? 0 : vat])].map((bp) => (
                <option key={bp} value={bp}>
                  {vatLabel(bp)}
                </option>
              ))}
            </Select>
          </Field>
          <Field
            label="Acompte à la commande (%)"
            htmlFor="start-deposit"
            hint="Vide : aucun acompte demandé."
          >
            <Input
              id="start-deposit"
              inputMode="decimal"
              value={deposit}
              placeholder="ex. 30"
              onChange={(e) => setDeposit(e.target.value)}
            />
          </Field>
        </div>
        <div className="mt-4 grid gap-4 @xl/page:grid-cols-2">
          <Field
            label="Conditions de règlement des devis (facultatif)"
            htmlFor="start-terms"
          >
            <Textarea
              id="start-terms"
              rows={2}
              maxLength={300}
              value={terms}
              placeholder="ex. Solde à 30 jours à la réception de la facture"
              onChange={(e) => setTerms(e.target.value)}
            />
          </Field>
          <Field
            label="Moyens de paiement acceptés (facultatif)"
            htmlFor="start-methods"
            hint="Écrits sur les devis et les factures."
          >
            <Input
              id="start-methods"
              maxLength={300}
              value={methods}
              placeholder="ex. Virement, chèque"
              onChange={(e) => setMethods(e.target.value)}
            />
          </Field>
        </div>
      </Card>

      {bad && <Alert tone="danger">{bad}</Alert>}
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" busy={save.busy}>
          Enregistrer les réglages
        </Button>
        {saved && (
          <span role="status" className="text-sm text-emerald-800">
            Réglages enregistrés
          </span>
        )}
      </div>
    </form>
  );
}

function SeriesRow({
  label,
  nextLabel,
  id,
  prefix,
  typed,
  server,
  preview,
  onPrefix,
  onNext,
}: {
  label: string;
  nextLabel: string;
  id: string;
  prefix: string;
  typed: string;
  server: DocumentSettings["quote"];
  preview: string;
  onPrefix: (value: string) => void;
  onNext: (value: string) => void;
}) {
  return (
    <li className="py-4 first:pt-0">
      <h3 className="text-sm font-semibold text-slate-900">{label}</h3>
      <div className="mt-2 grid gap-3 @lg/page:grid-cols-[9rem_11rem_1fr] @lg/page:items-end">
        <Field label="Préfixe" htmlFor={`${id}-prefix`}>
          <Input
            id={`${id}-prefix`}
            value={prefix}
            maxLength={20}
            className="w-full uppercase"
            onChange={(e) => onPrefix(e.target.value)}
          />
        </Field>
        <Field label="Commencer à" htmlFor={`${id}-next`}>
          <Input
            id={`${id}-next`}
            inputMode="numeric"
            value={typed}
            placeholder={String(server.next)}
            onChange={(e) => onNext(e.target.value)}
          />
        </Field>
        <p className="pb-2 text-sm text-slate-700" aria-live="polite">
          {nextLabel} : <strong>{preview}</strong>
          {(server.follows ?? server.last_number) && (
            <> · dernier : {server.follows ?? server.last_number}</>
          )}
        </p>
      </div>
      {server.follows && (
        <p className="mt-2 text-xs text-slate-600">
          Vos devis suivent le dernier numéro que vous avez saisi (
          {server.follows}). Changez le préfixe ou écrivez un premier numéro
          pour passer à cette série.
        </p>
      )}
    </li>
  );
}

/** The first page of an example with the company's own identity, as the form says now. */
function Preview({
  read,
  onBad,
}: {
  read: () => { json: object } | { problem: string };
  onBad: (problem: string | null) => void;
}) {
  const [shown, setShown] = useState<{ kind: string; url: string } | null>(
    null,
  );
  const make = useAction();
  useEffect(() => {
    if (shown) return () => URL.revokeObjectURL(shown.url);
  }, [shown]);

  async function show(kind: "quote" | "invoice") {
    const asked = read();
    if ("problem" in asked) return onBad(asked.problem);
    onBad(null);
    const picture = await make.run(() =>
      apiBlob("/document-settings/preview", {
        method: "POST",
        json: { ...asked.json, kind },
      }),
    );
    if (picture) setShown({ kind, url: URL.createObjectURL(picture) });
  }

  return (
    <div className="mt-5 border-t border-slate-200 pt-4">
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="button"
          variant="secondary"
          busy={make.busy}
          onClick={() => show("quote")}
        >
          Voir un devis avec vos données
        </Button>
        <Button
          type="button"
          variant="secondary"
          busy={make.busy}
          onClick={() => show("invoice")}
        >
          Voir une facture
        </Button>
      </div>
      {make.error && (
        <div className="mt-3">
          <Alert tone="danger">{make.error}</Alert>
        </div>
      )}
      {shown && (
        <figure className="mt-4">
          {/* eslint-disable-next-line @next/next/no-img-element -- a picture made just now */}
          <img
            src={shown.url}
            alt={
              shown.kind === "quote"
                ? "Exemple de devis à votre nom"
                : "Exemple de facture à votre nom"
            }
            className="mx-auto h-auto w-full max-w-3xl rounded border border-slate-300 bg-white shadow-sm"
          />
          <figcaption className="mt-2 text-center text-xs text-slate-600">
            Exemple : rien n&apos;est enregistré, ce numéro n&apos;est pas
            utilisé.
          </figcaption>
        </figure>
      )}
    </div>
  );
}
