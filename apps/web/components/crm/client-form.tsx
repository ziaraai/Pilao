"use client";

import { useEffect, useState } from "react";

import { Alert, Button, Field, Input, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { KIND_LABELS, searchKind } from "@/lib/crm";
import { useAction } from "@/lib/hooks";
import type {
  ClientKind,
  CompanyFound,
  CompanyLookup,
  CompanySearch,
  CrmClient,
} from "@/lib/types";

type Form = {
  kind: ClientKind;
  name: string;
  siret: string;
  address_line: string;
  postal_code: string;
  city: string;
  phone: string;
  email: string;
  notes: string;
  vat_number: string;
};

const EMPTY: Form = {
  kind: "company",
  name: "",
  siret: "",
  address_line: "",
  postal_code: "",
  city: "",
  phone: "",
  email: "",
  notes: "",
  vat_number: "",
};

const DOWN = "L'annuaire ne répond pas : saisissez les informations.";

function toForm(client: CrmClient | null): Form {
  if (!client) return EMPTY;
  return {
    kind: client.kind,
    name: client.name,
    siret: client.siret ?? "",
    address_line: client.address_line ?? "",
    postal_code: client.postal_code ?? "",
    city: client.city ?? "",
    phone: client.phone ?? "",
    email: client.email ?? "",
    notes: client.notes ?? "",
    vat_number: client.vat_number ?? "",
  };
}

/** Looks a company up in the national directory as one types: its SIRET (14 digits) or its
 * name (3 characters or more); the choice fills the form. */
function DirectorySearch({ onPick }: { onPick: (c: CompanyFound) => void }) {
  const [text, setText] = useState("");
  const [results, setResults] = useState<CompanyFound[] | null>(null);
  const [down, setDown] = useState(false);
  const [busy, setBusy] = useState(false);
  const kind = searchKind(text);

  useEffect(() => {
    if (!kind) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setBusy(true);
      try {
        if (kind === "siret") {
          const digits = text.replace(/\s/g, "");
          const found = await api<CompanyLookup>(
            `/companies/lookup?siret=${digits}`,
            { signal: controller.signal },
          );
          setDown(!found.available);
          setResults(found.company ? [found.company] : []);
        } else {
          const found = await api<CompanySearch>(
            `/crm/companies/search?q=${encodeURIComponent(text.trim())}`,
            { signal: controller.signal },
          );
          setDown(!found.available);
          setResults(found.results);
        }
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        setDown(true);
        setResults(null);
      } finally {
        setBusy(false);
      }
    }, 400);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [text, kind]);

  return (
    <div className="space-y-2">
      <Field
        label="SIRET ou nom de l'entreprise"
        htmlFor="client-search"
        hint="Pilao cherche dans l'annuaire des entreprises et remplit la fiche."
      >
        <Input
          id="client-search"
          value={text}
          autoComplete="off"
          onChange={(e) => {
            setText(e.target.value);
            setResults(null);
            setDown(false);
          }}
          placeholder="ex. 123 456 789 00012 ou Nettoyage Martin"
        />
      </Field>
      {busy && <p className="text-xs text-slate-500">Recherche…</p>}
      {down && <Alert tone="warning">{DOWN}</Alert>}
      {kind && results && results.length === 0 && !down && !busy && (
        <p className="text-sm text-slate-600">
          Aucune entreprise trouvée : saisissez les informations.
        </p>
      )}
      {results && results.length > 0 && (
        <ul
          aria-label="Entreprises trouvées"
          className="divide-y divide-slate-100 rounded-md ring-1 ring-slate-200"
        >
          {results.map((c) => (
            <li
              key={c.siret}
              className="flex items-center justify-between gap-3 px-3 py-2"
            >
              <div className="min-w-0 text-sm">
                <p className="font-semibold text-slate-900">{c.name}</p>
                <p className="text-slate-600">
                  {[c.postal_code, c.city].filter(Boolean).join(" ")} · SIRET{" "}
                  {c.siret}
                </p>
              </div>
              <Button
                type="button"
                variant="secondary"
                onClick={() => {
                  onPick(c);
                  setResults(null);
                  setText("");
                }}
              >
                Choisir
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** A client's card: created, or changed when ``client`` is given. */
export function ClientForm({
  client = null,
  onSaved,
  onCancel,
}: {
  client?: CrmClient | null;
  onSaved: (client: CrmClient) => void;
  onCancel?: () => void;
}) {
  const [form, setForm] = useState<Form>(() => toForm(client));
  const save = useAction();
  const set =
    (key: keyof Form) =>
    (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setForm((f) => ({ ...f, [key]: e.target.value }));

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const body = { ...form, siret: form.siret.replace(/\s/g, "") };
    const saved = await save.run(() =>
      client
        ? api<CrmClient>(`/crm/clients/${client.id}`, {
            method: "PUT",
            json: body,
          })
        : api<CrmClient>("/crm/clients", { json: body }),
    );
    if (saved) onSaved(saved);
  }

  const prefix = client ? `client-${client.id}` : "client-new";
  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      <fieldset>
        <legend className="text-sm font-medium text-slate-800">
          Type de client
        </legend>
        <div className="mt-1 flex flex-wrap gap-x-6 gap-y-2">
          {(Object.keys(KIND_LABELS) as ClientKind[]).map((kind) => (
            <label key={kind} className="flex items-center gap-2 text-sm">
              <input
                type="radio"
                name={`${prefix}-kind`}
                checked={form.kind === kind}
                onChange={() => setForm((f) => ({ ...f, kind }))}
              />
              {KIND_LABELS[kind]}
            </label>
          ))}
        </div>
      </fieldset>
      {form.kind !== "individual" && (
        <DirectorySearch
          onPick={(c) =>
            setForm((f) => ({
              ...f,
              name: c.name,
              siret: c.siret,
              address_line: c.address_line ?? "",
              postal_code: c.postal_code ?? "",
              city: c.city ?? "",
            }))
          }
        />
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nom" htmlFor={`${prefix}-name`}>
          <Input
            id={`${prefix}-name`}
            value={form.name}
            onChange={set("name")}
            required
          />
        </Field>
        {form.kind !== "individual" && (
          <Field label="SIRET" htmlFor={`${prefix}-siret`}>
            <Input
              id={`${prefix}-siret`}
              value={form.siret}
              onChange={set("siret")}
              inputMode="numeric"
            />
          </Field>
        )}
        {form.kind !== "individual" && (
          <Field
            label="N° de TVA intracommunautaire (facultatif)"
            htmlFor={`${prefix}-vat`}
            hint="Imprimé sur ses factures."
          >
            <Input
              id={`${prefix}-vat`}
              value={form.vat_number}
              placeholder="Ex. : FR44 732829320"
              onChange={set("vat_number")}
            />
          </Field>
        )}
        <Field label="Adresse" htmlFor={`${prefix}-address`}>
          <Input
            id={`${prefix}-address`}
            value={form.address_line}
            onChange={set("address_line")}
          />
        </Field>
        <div className="grid grid-cols-[7rem_1fr] gap-3">
          <Field label="Code postal" htmlFor={`${prefix}-cp`}>
            <Input
              id={`${prefix}-cp`}
              value={form.postal_code}
              onChange={set("postal_code")}
              inputMode="numeric"
            />
          </Field>
          <Field label="Ville" htmlFor={`${prefix}-city`}>
            <Input
              id={`${prefix}-city`}
              value={form.city}
              onChange={set("city")}
            />
          </Field>
        </div>
        <Field label="Téléphone" htmlFor={`${prefix}-phone`}>
          <Input
            id={`${prefix}-phone`}
            type="tel"
            value={form.phone}
            onChange={set("phone")}
          />
        </Field>
        <Field label="E-mail" htmlFor={`${prefix}-email`}>
          <Input
            id={`${prefix}-email`}
            type="email"
            value={form.email}
            onChange={set("email")}
          />
        </Field>
      </div>
      <Field
        label="Remarques"
        htmlFor={`${prefix}-notes`}
        hint="Ce qu'il faut savoir sur ce client (accès, horaires, habitudes)."
      >
        <Textarea
          id={`${prefix}-notes`}
          rows={2}
          value={form.notes}
          onChange={set("notes")}
        />
      </Field>
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" busy={save.busy}>
          {client ? "Enregistrer" : "Créer le client"}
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
