"use client";

import { useState, type FormEvent, type ReactNode } from "react";

import { ConfirmWindow } from "@/components/crm/invoice-actions";
import { AddedLines } from "@/components/dossier/added-lines";
import { GlobalPriceBox, VAT_RATES } from "@/components/dossier/quote";
import { Alert, Button, Card, Field, Input, Select } from "@/components/ui";
import { api, apiDone } from "@/lib/api";
import {
  QUOTE_NUMBER_MAX,
  emptyRow,
  linesProblem,
  quoteNumberError,
  rowsFromAdded,
  vatLabel,
} from "@/lib/consultation";
import { KIND_LABELS, LOST_REASONS, STAGE_LABELS } from "@/lib/crm";
import { parisToday } from "@/lib/crm-execution";
import { useAction, useApi } from "@/lib/hooks";
import {
  type ClientDraft,
  type ImportDraft,
  clientDraft,
  draftProblem,
  importBody,
  lineNotes,
  notesOn,
  totalCheck,
} from "@/lib/quote-import";
import type {
  ClientKind,
  CrmClientItem,
  CrmQuote,
  ImportNote,
  LostReason,
  QuoteFound,
  QuoteImport,
  QuoteStage,
  Rates,
} from "@/lib/types";

const NOTHING: QuoteFound = {
  client: {},
  site_address: null,
  title: null,
  number: null,
  issued_on: null,
  validity_days: 30,
  lines: [],
  vat_bp: 2000,
  total_ht_cents: 0,
  written_ht_cents: null,
  written_ttc_cents: null,
  notes: [],
};

function firstDraft(item: QuoteImport): ImportDraft {
  const found = item.found ?? NOTHING;
  return {
    clientId: item.clients[0]?.id ?? "",
    client: clientDraft(found.client),
    contact: found.client.contact_name ?? "",
    site: found.site_address ?? "",
    title: found.title ?? "",
    number: found.number ?? "",
    issuedOn: found.issued_on ?? "",
    validity: String(found.validity_days),
    vatBp: found.vat_bp,
    rows: found.lines.length ? rowsFromAdded(found.lines) : [emptyRow()],
    globalPrice: false,
    stage: "draft",
    lostReason: "",
  };
}

/** A field with what to check on it: yellow, until the quote is saved. */
function Checked({
  notes,
  on,
  also,
  ...field
}: {
  notes: ImportNote[];
  on: string;
  /** Another thing to say of it (a number already used). */
  also?: string | null;
  label: string;
  htmlFor: string;
  hint?: string;
  children: ReactNode;
}) {
  const text = [notesOn(notes, on), also].filter(Boolean).join(" ");
  if (!text) return <Field {...field} />;
  return (
    <div className="rounded-md bg-amber-50 p-2 ring-1 ring-amber-300">
      <Field {...field} hint={undefined} />
      <p className="mt-1 text-xs text-amber-900">{text}</p>
    </div>
  );
}

function ClientPart({
  item,
  draft,
  change,
}: {
  item: QuoteImport;
  draft: ImportDraft;
  change: (patch: Partial<ImportDraft>) => void;
}) {
  const [known, setKnown] = useState(item.clients.length > 0);
  const clients = useApi<CrmClientItem[]>(known ? "/crm/clients" : null);
  const notes = item.found?.notes ?? [];
  const set = (key: keyof ClientDraft, value: string) =>
    change({ client: { ...draft.client, [key]: value } });
  const likely = new Set(item.clients.map((c) => c.id));
  const others = (clients.data ?? []).filter((c) => !likely.has(c.id));
  const text = (key: Exclude<keyof ClientDraft, "kind">, label: string) => (
    <Field label={label} htmlFor={`import-client-${key}`}>
      <Input
        id={`import-client-${key}`}
        value={draft.client[key]}
        maxLength={key === "name" ? 200 : 300}
        onChange={(e) => set(key, e.target.value)}
      />
    </Field>
  );

  return (
    <fieldset className="space-y-4">
      <legend className="text-sm font-semibold text-slate-900">
        Le client
      </legend>
      <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
        <label className="flex items-center gap-2">
          <input
            type="radio"
            name="import-client"
            checked={known}
            onChange={() => {
              setKnown(true);
              change({ clientId: item.clients[0]?.id ?? "" });
            }}
          />
          Déjà dans mes clients
        </label>
        <label className="flex items-center gap-2">
          <input
            type="radio"
            name="import-client"
            checked={!known}
            onChange={() => {
              setKnown(false);
              change({ clientId: "" });
            }}
          />
          Nouveau client
        </label>
      </div>
      {known ? (
        <Field
          label="Client"
          htmlFor="import-client"
          hint="Sa fiche garde ce que vous avez saisi : le devis complète seulement les cases vides."
        >
          <Select
            id="import-client"
            value={draft.clientId}
            onChange={(e) => change({ clientId: e.target.value })}
          >
            <option value="">Choisir le client…</option>
            {[...item.clients, ...others].map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        </Field>
      ) : (
        <div className="grid gap-3 @lg/page:grid-cols-2">
          <Checked
            notes={notes}
            on="client.name"
            label="Nom"
            htmlFor="import-client-name"
          >
            <Input
              id="import-client-name"
              value={draft.client.name}
              maxLength={200}
              onChange={(e) => set("name", e.target.value)}
            />
          </Checked>
          <Field label="Type" htmlFor="import-client-kind">
            <Select
              id="import-client-kind"
              value={draft.client.kind}
              onChange={(e) => set("kind", e.target.value)}
            >
              {(Object.keys(KIND_LABELS) as ClientKind[]).map((k) => (
                <option key={k} value={k}>
                  {KIND_LABELS[k]}
                </option>
              ))}
            </Select>
          </Field>
          {text("address_line", "Adresse")}
          <div className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-3">
            {text("postal_code", "Code postal")}
            {text("city", "Ville")}
          </div>
          {text("email", "E-mail")}
          {text("phone", "Téléphone")}
          {draft.client.kind !== "individual" && text("siret", "SIRET")}
          <Field label="Personne à contacter" htmlFor="import-contact">
            <Input
              id="import-contact"
              value={draft.contact}
              maxLength={200}
              onChange={(e) => change({ contact: e.target.value })}
            />
          </Field>
        </div>
      )}
    </fieldset>
  );
}

/** What was read, corrected by the company, then saved in one go (ADR-080). */
export function ImportReview({
  item,
  onSaved,
  onDropped,
}: {
  item: QuoteImport;
  onSaved: (quote: CrmQuote) => void;
  onDropped: () => void;
}) {
  const [draft, setDraft] = useState(() => firstDraft(item));
  const [bad, setBad] = useState<string | null>(null);
  const [dropping, setDropping] = useState(false);
  const save = useAction();
  const rates = useApi<Rates>("/profile/rates");
  const change = (patch: Partial<ImportDraft>) =>
    setDraft((d) => ({ ...d, ...patch }));
  const found = item.found ?? NOTHING;
  const notes = found.notes;
  const general = [notesOn(notes, "file"), ...lineNotes(notes)].filter(
    (t): t is string => Boolean(t),
  );
  const total = totalCheck(draft.rows, draft.vatBp, found);
  const taken =
    item.number_taken && draft.number.trim() === found.number
      ? `Ce numéro est déjà celui d'un de vos devis (${item.number_taken}).`
      : null;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const problem =
      draftProblem(draft, parisToday()) ??
      quoteNumberError(draft.number) ??
      linesProblem(draft.rows);
    setBad(problem);
    if (problem) return;
    const quote = await save.run(() =>
      api<CrmQuote>(`/crm/quote-imports/${item.id}/save`, {
        json: importBody(draft),
      }),
    );
    if (quote) onSaved(quote);
  }

  return (
    <Card title="À vérifier, puis à enregistrer" color="green">
      <form
        onSubmit={onSubmit}
        noValidate
        className="@container/page space-y-6"
      >
        {general.length > 0 && (
          <Alert tone="warning">
            <ul className="space-y-1">
              {general.map((t) => (
                <li key={t}>{t}</li>
              ))}
            </ul>
          </Alert>
        )}
        <ClientPart item={item} draft={draft} change={change} />

        <fieldset className="space-y-4">
          <legend className="text-sm font-semibold text-slate-900">
            Le devis
          </legend>
          <Field label="Objet du devis" htmlFor="import-title">
            <Input
              id="import-title"
              value={draft.title}
              maxLength={300}
              onChange={(e) => change({ title: e.target.value })}
            />
          </Field>
          <div className="grid gap-3 @lg/page:grid-cols-2">
            <Checked
              notes={notes}
              on="number"
              also={taken}
              label="N° du devis"
              htmlFor="import-number"
            >
              <Input
                id="import-number"
                value={draft.number}
                maxLength={QUOTE_NUMBER_MAX + 10}
                placeholder="Donné par Pilao"
                onChange={(e) => change({ number: e.target.value })}
              />
            </Checked>
            <Checked
              notes={notes}
              on="issued_on"
              label="Date du devis"
              htmlFor="import-date"
            >
              <Input
                id="import-date"
                type="date"
                value={draft.issuedOn}
                max={parisToday()}
                onChange={(e) => change({ issuedOn: e.target.value })}
              />
            </Checked>
            <Field label="Validité (jours)" htmlFor="import-validity">
              <Input
                id="import-validity"
                inputMode="numeric"
                value={draft.validity}
                onChange={(e) => change({ validity: e.target.value })}
              />
            </Field>
            <Checked notes={notes} on="vat" label="TVA" htmlFor="import-vat">
              <Select
                id="import-vat"
                value={draft.vatBp}
                onChange={(e) => change({ vatBp: Number(e.target.value) })}
              >
                {[...new Set([...VAT_RATES, draft.vatBp])].map((bp) => (
                  <option key={bp} value={bp}>
                    {vatLabel(bp)}
                  </option>
                ))}
              </Select>
            </Checked>
          </div>
          <Field
            label="Adresse d'intervention"
            htmlFor="import-site"
            hint="Laissez vide si c'est celle du client."
          >
            <Input
              id="import-site"
              value={draft.site}
              maxLength={300}
              onChange={(e) => change({ site: e.target.value })}
            />
          </Field>
        </fieldset>

        <AddedLines
          hint="Comparez chaque ligne avec votre devis. Une remise s'écrit avec un prix négatif : -50."
          rows={draft.rows}
          onChange={(rows) => change({ rows })}
          lumpSum
          withCost
          hourlyRateCents={rates.data?.hourly_rate_cents ?? null}
        />
        {total && (
          <Alert tone={total.ok ? "ok" : "warning"}>{total.text}</Alert>
        )}
        <GlobalPriceBox
          checked={draft.globalPrice}
          onChange={(globalPrice) => change({ globalPrice })}
        />

        <fieldset className="grid gap-3 @lg/page:grid-cols-2">
          <Field label="Où en est ce devis ?" htmlFor="import-stage">
            <Select
              id="import-stage"
              value={draft.stage}
              onChange={(e) => change({ stage: e.target.value as QuoteStage })}
            >
              {(Object.keys(STAGE_LABELS) as QuoteStage[]).map((s) => (
                <option key={s} value={s}>
                  {STAGE_LABELS[s]}
                </option>
              ))}
            </Select>
          </Field>
          {draft.stage === "lost" && (
            <Field label="Pourquoi ?" htmlFor="import-lost">
              <Select
                id="import-lost"
                value={draft.lostReason}
                onChange={(e) =>
                  change({ lostReason: e.target.value as LostReason | "" })
                }
              >
                <option value="">Choisir…</option>
                {LOST_REASONS.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.label}
                  </option>
                ))}
              </Select>
            </Field>
          )}
        </fieldset>

        {bad && (
          <p role="alert" className="text-sm text-red-700">
            {bad}
          </p>
        )}
        {save.error && <Alert tone="danger">{save.error}</Alert>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" busy={save.busy}>
            Enregistrer le devis
          </Button>
          <Button
            type="button"
            variant="ghost"
            onClick={() => setDropping(true)}
          >
            Ne pas importer
          </Button>
        </div>
      </form>
      {dropping && (
        <DropImport
          id={item.id}
          onClose={() => setDropping(false)}
          onDropped={onDropped}
        />
      )}
    </Card>
  );
}

export function DropImport({
  id,
  onClose,
  onDropped,
}: {
  id: string;
  onClose: () => void;
  onDropped: () => void;
}) {
  return (
    <ConfirmWindow
      id="import-drop"
      title="Ne pas importer ce devis"
      confirmLabel="Supprimer le fichier"
      danger
      onConfirm={async () => {
        await apiDone(`/crm/quote-imports/${id}`, { method: "DELETE" });
        onDropped();
      }}
      onClose={onClose}
    >
      <p>Le fichier déposé et ce que Pilao en a lu sont supprimés.</p>
    </ConfirmWindow>
  );
}
