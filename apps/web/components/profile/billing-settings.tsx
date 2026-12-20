"use client";

import { useState, type ReactNode } from "react";

import { Alert, Button, Card, Field, Input, Textarea } from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import { nextNumberPreview, parsePercent, percentInput } from "@/lib/invoices";
import { useApi } from "@/lib/hooks";
import type { BillingSettings, VatRegime } from "@/lib/types";

type Text =
  | "vat_number"
  | "capital"
  | "registry"
  | "insurer"
  | "iban"
  | "bic"
  | "penalty_text"
  | "mediator"
  | "invoice_prefix"
  | "footer";

const FRANCHISE = "TVA non applicable, art. 293 B du CGI";

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset className="space-y-4 border-t border-slate-200 pt-4 first:border-t-0 first:pt-0">
      <legend className="text-sm font-semibold text-brand-navy">{title}</legend>
      {children}
    </fieldset>
  );
}

/**
 * The « Facturation » tab of the Profile (CRM, lot 3, ADR-060): the mentions the law asks on
 * an invoice, the payment terms, the VAT, the mediator for a person, the markup of the
 * products, the numbering and the free text at the bottom. A mention left empty is never
 * invented: the invoice that needs it waits for it.
 */
export function BillingSettingsCard() {
  const settings = useApi<BillingSettings>("/crm/billing-settings");
  if (settings.error) return <Alert tone="danger">{settings.error}</Alert>;
  if (!settings.data) return null;
  return (
    <Card title="Facturation" color="brand" icon="invoice">
      <BillingSettingsForm
        settings={settings.data}
        onSaved={(s) => settings.setData(s)}
      />
    </Card>
  );
}

export function BillingSettingsForm({
  settings,
  onSaved,
}: {
  settings: BillingSettings;
  onSaved: (s: BillingSettings) => void;
}) {
  const [text, setText] = useState<Record<Text, string>>({
    vat_number: settings.vat_number ?? "",
    capital: settings.capital ?? "",
    registry: settings.registry ?? "",
    insurer: settings.insurer ?? "",
    iban: settings.iban ?? "",
    bic: settings.bic ?? "",
    penalty_text: settings.penalty_text,
    mediator: settings.mediator ?? "",
    invoice_prefix: settings.invoice_prefix,
    footer: settings.footer ?? "",
  });
  const [days, setDays] = useState(String(settings.payment_days));
  const [regime, setRegime] = useState<VatRegime>(settings.vat_regime);
  const [debits, setDebits] = useState(settings.vat_on_debits);
  const [markup, setMarkup] = useState(
    percentInput(settings.products_markup_bp),
  );
  const [startSeq, setStartSeq] = useState(
    settings.start_seq?.toString() ?? "",
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);

  const set = (key: Text) => (e: { target: { value: string } }) =>
    setText((old) => ({ ...old, [key]: e.target.value }));

  function input(key: Text, label: string, hint?: string, placeholder = "") {
    return (
      <Field
        label={label}
        htmlFor={`billing-${key}`}
        hint={hint}
        error={errors[key]}
      >
        <Input
          id={`billing-${key}`}
          value={text[key]}
          placeholder={placeholder}
          aria-invalid={Boolean(errors[key])}
          onChange={set(key)}
        />
      </Field>
    );
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setSaved(false);
    setError(null);
    const local: Record<string, string> = {};
    const markupBp = parsePercent(markup);
    if (markupBp === null)
      local.products_markup_bp = "Un pourcentage, par exemple 15 ou 12,5.";
    const dayCount = Number(days);
    if (!/^\d{1,2}$/.test(days.trim()) || dayCount > 60)
      local.payment_days = "Un nombre de jours de 0 à 60.";
    const seq = startSeq.trim();
    if (seq && !/^\d{1,6}$/.test(seq))
      local.start_seq = "Un nombre entier, par exemple 118.";
    setErrors(local);
    if (Object.keys(local).length) return;
    setBusy(true);
    try {
      const next = await api<BillingSettings>("/crm/billing-settings", {
        method: "PUT",
        json: {
          ...text,
          payment_days: dayCount,
          vat_regime: regime,
          vat_on_debits: debits,
          products_markup_bp: markupBp,
          start_seq: seq ? Number(seq) : null,
        },
      });
      setSaved(true);
      setStartSeq(next.start_seq?.toString() ?? "");
      onSaved(next);
    } catch (err) {
      if (err instanceof ApiError && Object.keys(err.fields).length)
        setErrors(err.fields);
      else if (err instanceof ApiError && err.code === "number_passed")
        setErrors({ start_seq: err.message });
      else setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="space-y-6" onSubmit={submit} noValidate>
      <p className="text-sm text-slate-600">
        Ces informations figurent sur chacune de vos factures. Une mention
        obligatoire laissée vide bloque l&apos;émission de la facture qui en a
        besoin : Pilao ne l&apos;invente jamais.
      </p>

      <Group title="Mentions légales">
        <div className="grid gap-4 sm:grid-cols-2">
          {input(
            "vat_number",
            "N° de TVA intracommunautaire",
            undefined,
            "Ex. : FR44 732829320",
          )}
          {input(
            "capital",
            "Capital social",
            "Pour une société.",
            "Ex. : 10 000 €",
          )}
          {input(
            "registry",
            "RCS ou RM et ville",
            undefined,
            "Ex. : RCS Lyon 732 829 320",
          )}
          {input(
            "insurer",
            "Assureur et couverture",
            "Obligatoire dans le BTP (décennale).",
            "Ex. : Exemple Assurances, décennale, France entière",
          )}
        </div>
      </Group>

      <Group title="Paiement">
        <div className="grid gap-4 sm:grid-cols-2">
          {input("iban", "IBAN", undefined, "FR76 …")}
          {input("bic", "BIC", undefined, "Ex. : AGRIFRPP")}
          <Field
            label="Délai de paiement (jours)"
            htmlFor="billing-days"
            hint="30 jours par défaut, 60 au plus."
            error={errors.payment_days}
          >
            <Input
              id="billing-days"
              inputMode="numeric"
              value={days}
              aria-invalid={Boolean(errors.payment_days)}
              onChange={(e) => setDays(e.target.value)}
            />
          </Field>
          <Field
            label="Pénalités de retard"
            htmlFor="billing-penalty_text"
            hint="L'indemnité de 40 € s'ajoute d'elle-même pour un client professionnel ou public."
            error={errors.penalty_text}
          >
            <Input
              id="billing-penalty_text"
              value={text.penalty_text}
              onChange={set("penalty_text")}
            />
          </Field>
        </div>
      </Group>

      <Group title="TVA">
        <div className="space-y-2 text-sm">
          <label className="flex items-start gap-2">
            <input
              type="radio"
              name="vat-regime"
              className="mt-1"
              checked={regime === "normal"}
              onChange={() => setRegime("normal")}
            />
            <span>Régime normal : TVA facturée</span>
          </label>
          <label className="flex items-start gap-2">
            <input
              type="radio"
              name="vat-regime"
              className="mt-1"
              checked={regime === "franchise"}
              onChange={() => setRegime("franchise")}
            />
            <span>
              Franchise en base : « {FRANCHISE} » (aucune TVA sur vos factures)
            </span>
          </label>
          {regime === "normal" && (
            <label className="flex items-start gap-2">
              <input
                type="checkbox"
                className="mt-1"
                checked={debits}
                onChange={(e) => setDebits(e.target.checked)}
              />
              <span>
                TVA acquittée sur les débits (option pour les prestations de
                services)
              </span>
            </label>
          )}
        </div>
      </Group>

      <Group title="Particuliers">
        <Field
          label="Médiateur de la consommation"
          htmlFor="billing-mediator"
          hint="Nom et adresse (site internet) du médiateur : obligatoire sur une facture ou un devis à un particulier."
          error={errors.mediator}
        >
          <Textarea
            id="billing-mediator"
            rows={2}
            value={text.mediator}
            onChange={set("mediator")}
          />
        </Field>
      </Group>

      <Group title="Produits">
        <Field
          label="Majoration des produits (%)"
          htmlFor="billing-markup"
          hint="Le prix de vente d'un produit sans prix : son coût majoré de ce pourcentage."
          error={errors.products_markup_bp}
        >
          <Input
            id="billing-markup"
            inputMode="decimal"
            placeholder="Ex. : 15"
            value={markup}
            aria-invalid={Boolean(errors.products_markup_bp)}
            onChange={(e) => setMarkup(e.target.value)}
          />
        </Field>
      </Group>

      <Group title="Numérotation">
        <div className="grid gap-4 sm:grid-cols-2">
          {input(
            "invoice_prefix",
            "Préfixe des factures",
            "1 à 10 lettres ou chiffres ; « AV » est réservé aux avoirs.",
          )}
          <Field
            label="Prochain numéro (facultatif)"
            htmlFor="billing-start_seq"
            hint="Pour suivre la numérotation de votre ancien logiciel."
            error={errors.start_seq}
          >
            <Input
              id="billing-start_seq"
              inputMode="numeric"
              placeholder="Ex. : 118"
              value={startSeq}
              aria-invalid={Boolean(errors.start_seq)}
              onChange={(e) => setStartSeq(e.target.value)}
            />
          </Field>
        </div>
        <p className="text-sm text-slate-700" aria-live="polite">
          Prochaine facture :{" "}
          <strong>
            {nextNumberPreview(
              text.invoice_prefix,
              startSeq,
              settings.next_number,
            )}
          </strong>
          {settings.last_number && (
            <> · Dernière émise : {settings.last_number}</>
          )}
        </p>
      </Group>

      <Group title="Bas de facture">
        <Field
          label="Texte libre (facultatif)"
          htmlFor="billing-footer"
          hint="Ex. : conditions particulières, remerciements."
          error={errors.footer}
        >
          <Textarea
            id="billing-footer"
            rows={3}
            value={text.footer}
            onChange={set("footer")}
          />
        </Field>
      </Group>

      {Object.keys(errors).length > 0 && (
        <Alert tone="danger">
          Certaines informations sont à corriger : voyez sous les champs.
        </Alert>
      )}
      {error && <Alert tone="danger">{error}</Alert>}
      <div className="flex items-center gap-3">
        <Button type="submit" busy={busy}>
          Enregistrer la facturation
        </Button>
        {saved && (
          <span role="status" className="text-sm text-emerald-800">
            Facturation enregistrée
          </span>
        )}
      </div>
    </form>
  );
}
