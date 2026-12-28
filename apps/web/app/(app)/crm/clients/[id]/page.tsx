"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { ClientForm } from "@/components/crm/client-form";
import { InvoicesCard } from "@/components/crm/invoice-cards";
import { PricesOnly, useSeesPrices } from "@/components/prices-only";
import { RestoreButton } from "@/components/crm/archives";
import { DeleteButton } from "@/components/delete-button";
import {
  Alert,
  Badge,
  Button,
  Card,
  Field,
  Input,
  Loading,
  PageTitle,
  Textarea,
} from "@/components/ui";
import { api, apiDone } from "@/lib/api";
import { KIND_LABELS, historyLabel } from "@/lib/crm";
import { formatDate } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import type {
  CrmClient,
  CrmContact,
  CrmHistoryItem,
  CrmSite,
} from "@/lib/types";

const HISTORY_HREF: Record<string, (id: string) => string> = {
  quote: (id) => `/crm/devis/${id}`,
  contract: (id) => `/crm/contrats/${id}`,
  bid: (id) => `/dossiers/${id}`,
};

/** A small form of named text fields, for a contact or an address. */
type FieldSpec = { key: string; label: string; type?: string };

function LineForm({
  idPrefix,
  fields,
  initial,
  save,
  onDone,
}: {
  idPrefix: string;
  fields: FieldSpec[];
  initial: Record<string, string>;
  save: (values: Record<string, string>) => Promise<unknown>;
  onDone: () => void;
}) {
  const [values, setValues] = useState(initial);
  const action = useAction();

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const done = await action.run(() => save(values));
    if (done !== undefined) onDone();
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3 rounded-lg bg-slate-50 p-4">
      <div className="grid gap-3 @2xl/page:grid-cols-2">
        {fields.map((f) => (
          <Field key={f.key} label={f.label} htmlFor={`${idPrefix}-${f.key}`}>
            <Input
              id={`${idPrefix}-${f.key}`}
              type={f.type ?? "text"}
              value={values[f.key] ?? ""}
              onChange={(e) =>
                setValues((v) => ({ ...v, [f.key]: e.target.value }))
              }
            />
          </Field>
        ))}
      </div>
      {action.error && <Alert tone="danger">{action.error}</Alert>}
      <div className="flex gap-2">
        <Button type="submit" busy={action.busy}>
          Enregistrer
        </Button>
        <Button type="button" variant="ghost" onClick={onDone}>
          Annuler
        </Button>
      </div>
    </form>
  );
}

const CONTACT_FIELDS: FieldSpec[] = [
  { key: "name", label: "Nom" },
  { key: "role", label: "Fonction" },
  { key: "email", label: "E-mail", type: "email" },
  { key: "phone", label: "Téléphone", type: "tel" },
];

const SITE_FIELDS: FieldSpec[] = [
  { key: "name", label: "Nom du lieu" },
  { key: "address_line", label: "Adresse" },
  { key: "postal_code", label: "Code postal" },
  { key: "city", label: "Ville" },
];

function asValues(
  item: object | null,
  fields: FieldSpec[],
): Record<string, string> {
  const source = (item ?? {}) as Record<string, string | null>;
  return Object.fromEntries(fields.map((f) => [f.key, source[f.key] ?? ""]));
}

/** Contacts or addresses: one line each, « Modifier » and « Supprimer », then « Ajouter ». */
function LinesCard<T extends { id: string; name: string }>({
  title,
  idPrefix,
  items,
  fields,
  describe,
  addPath,
  itemPath,
  addLabel,
  emptyText,
  onChanged,
}: {
  title: string;
  idPrefix: string;
  items: T[];
  fields: FieldSpec[];
  describe: (item: T) => string;
  addPath: string;
  itemPath: (id: string) => string;
  addLabel: string;
  emptyText: string;
  onChanged: () => void;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  const remove = useAction();

  async function onDelete(item: T) {
    if (!window.confirm(`Supprimer « ${item.name} » ?`)) return;
    const done = await remove.run(() =>
      apiDone(itemPath(item.id), { method: "DELETE" }),
    );
    if (done !== undefined) onChanged();
  }

  const finish = () => {
    setEditing(null);
    onChanged();
  };

  return (
    <Card
      title={title}
      color="green"
      actions={
        editing !== "new" && (
          <Button variant="secondary" onClick={() => setEditing("new")}>
            {addLabel}
          </Button>
        )
      }
    >
      {remove.error && <Alert tone="danger">{remove.error}</Alert>}
      {items.length === 0 && editing !== "new" && (
        <p className="text-sm text-slate-600">{emptyText}</p>
      )}
      <ul className="space-y-3">
        {items.map((item) =>
          editing === item.id ? (
            <li key={item.id}>
              <LineForm
                idPrefix={`${idPrefix}-${item.id}`}
                fields={fields}
                initial={asValues(item, fields)}
                save={(values) =>
                  api(itemPath(item.id), { method: "PUT", json: values })
                }
                onDone={finish}
              />
            </li>
          ) : (
            <li
              key={item.id}
              className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3 last:border-0"
            >
              <div className="min-w-0">
                <p className="font-semibold text-slate-900">{item.name}</p>
                <p className="text-sm text-slate-700">{describe(item)}</p>
              </div>
              <div className="flex gap-2">
                <Button variant="ghost" onClick={() => setEditing(item.id)}>
                  Modifier
                </Button>
                <Button variant="ghost" onClick={() => onDelete(item)}>
                  Supprimer
                </Button>
              </div>
            </li>
          ),
        )}
      </ul>
      {editing === "new" && (
        <LineForm
          idPrefix={`${idPrefix}-new`}
          fields={fields}
          initial={asValues(null, fields)}
          save={(values) => api(addPath, { method: "POST", json: values })}
          onDone={finish}
        />
      )}
    </Card>
  );
}

function NotesCard({
  clientId,
  onChanged,
}: {
  clientId: string;
  onChanged: () => void;
}) {
  const [body, setBody] = useState("");
  const add = useAction();

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!body.trim()) return;
    const done = await add.run(() =>
      api(`/crm/clients/${clientId}/notes`, {
        method: "POST",
        json: { body },
      }),
    );
    if (done !== undefined) {
      setBody("");
      onChanged();
    }
  }

  return (
    <Card title="Ajouter une note" color="green">
      <form onSubmit={onSubmit} className="space-y-3">
        <Field
          label="Note"
          htmlFor="crm-note"
          hint="Un appel, un rendez-vous, une demande : elle rejoint l'historique."
        >
          <Textarea
            id="crm-note"
            rows={3}
            value={body}
            onChange={(e) => setBody(e.target.value)}
          />
        </Field>
        {add.error && <Alert tone="danger">{add.error}</Alert>}
        <Button type="submit" busy={add.busy} disabled={!body.trim()}>
          Ajouter la note
        </Button>
      </form>
    </Card>
  );
}

function HistoryCard({
  items,
  onChanged,
}: {
  items: CrmHistoryItem[];
  onChanged: () => void;
}) {
  const remove = useAction();
  const seesPrices = useSeesPrices();

  async function onDelete(id: string) {
    if (!window.confirm("Supprimer cette note ?")) return;
    const done = await remove.run(() =>
      apiDone(`/crm/notes/${id}`, { method: "DELETE" }),
    );
    if (done !== undefined) onChanged();
  }

  return (
    <Card title="Historique" color="slate">
      {remove.error && <Alert tone="danger">{remove.error}</Alert>}
      {items.length === 0 ? (
        <p className="text-sm text-slate-600">
          Rien encore : les devis, contrats, dossiers et notes de ce client
          s&apos;afficheront ici.
        </p>
      ) : (
        <ol className="space-y-3">
          {items.map((h) => {
            const href =
              h.kind === "quote" && !seesPrices
                ? undefined
                : HISTORY_HREF[h.kind]?.(h.id);
            return (
              <li
                key={`${h.kind}-${h.id}`}
                className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3 last:border-0"
              >
                <div className="min-w-0">
                  <p className="text-xs text-slate-600">
                    {formatDate(h.at)} · {historyLabel(h.kind)}
                  </p>
                  {href ? (
                    <Link
                      href={href}
                      className="font-semibold text-brand-navy underline"
                    >
                      {h.title}
                    </Link>
                  ) : (
                    <p className="whitespace-pre-line text-sm text-slate-900">
                      {h.title}
                    </p>
                  )}
                  {h.detail && (
                    <p className="text-sm text-slate-700">{h.detail}</p>
                  )}
                </div>
                {h.kind === "note" && (
                  <Button variant="ghost" onClick={() => onDelete(h.id)}>
                    Supprimer
                  </Button>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </Card>
  );
}

function joinAddress(
  line: string | null,
  postal: string | null,
  city: string | null,
): string {
  const town = [postal, city].filter(Boolean).join(" ");
  return [line, town].filter(Boolean).join(", ");
}

export default function ClientPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const client = useApi<CrmClient>(`/crm/clients/${id}`);
  const [editing, setEditing] = useState(false);
  const seesPrices = useSeesPrices();

  if (client.error && !client.data)
    return <Alert tone="danger">{client.error}</Alert>;
  const c = client.data;
  if (!c) return <Loading />;
  const address = joinAddress(c.address_line, c.postal_code, c.city);

  return (
    <div className="space-y-6">
      <p>
        <Link href="/crm/clients" className="text-sm text-brand-navy underline">
          ← Tous les clients
        </Link>
      </p>
      <PageTitle
        title={c.name}
        subtitle={KIND_LABELS[c.kind]}
        icon="clients"
        color="green"
        actions={
          !c.archived_at &&
          seesPrices && (
            <div className="flex flex-wrap gap-2">
              <Link
                href={`/crm/devis/nouveau?client=${c.id}`}
                className="rounded-lg bg-brand-navy px-4 py-2 text-sm font-semibold text-white hover:opacity-90"
              >
                Nouveau devis
              </Link>
              <Link
                href={`/crm/contrats/nouveau?client=${c.id}`}
                className="rounded-lg bg-white px-4 py-2 text-sm font-semibold text-brand-navy ring-1 ring-inset ring-slate-300 hover:bg-slate-50"
              >
                Nouveau contrat
              </Link>
            </div>
          )
        }
      />
      {c.archived_at && (
        <Alert tone="warning">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span>
              Client archivé le {formatDate(c.archived_at)} : il n&apos;apparaît
              plus dans la liste, ses devis et contrats restent consultables.
            </span>
            <RestoreButton
              path={`/crm/clients/${id}`}
              name={c.name}
              onRestored={client.reload}
            />
          </div>
        </Alert>
      )}

      <Card
        title="Coordonnées"
        color="green"
        actions={
          !editing &&
          !c.archived_at && (
            <Button variant="secondary" onClick={() => setEditing(true)}>
              Modifier
            </Button>
          )
        }
      >
        {editing ? (
          <ClientForm
            client={c}
            onSaved={(saved) => {
              client.setData({ ...c, ...saved });
              setEditing(false);
              client.reload();
            }}
            onCancel={() => setEditing(false)}
          />
        ) : (
          <dl className="grid gap-x-6 gap-y-3 text-sm @2xl/page:grid-cols-2">
            <div>
              <dt className="text-slate-600">Type</dt>
              <dd className="text-slate-900">
                <Badge>{KIND_LABELS[c.kind]}</Badge>
              </dd>
            </div>
            {c.siret && (
              <div>
                <dt className="text-slate-600">SIRET</dt>
                <dd className="text-slate-900">{c.siret}</dd>
              </div>
            )}
            <div>
              <dt className="text-slate-600">Adresse</dt>
              <dd className="text-slate-900">{address || "—"}</dd>
            </div>
            <div>
              <dt className="text-slate-600">Téléphone</dt>
              <dd className="text-slate-900">
                {c.phone ? (
                  <a href={`tel:${c.phone}`} className="underline">
                    {c.phone}
                  </a>
                ) : (
                  "—"
                )}
              </dd>
            </div>
            <div>
              <dt className="text-slate-600">E-mail</dt>
              <dd className="text-slate-900">
                {c.email ? (
                  <a href={`mailto:${c.email}`} className="underline">
                    {c.email}
                  </a>
                ) : (
                  "—"
                )}
              </dd>
            </div>
            {c.notes && (
              <div className="@2xl/page:col-span-2">
                <dt className="text-slate-600">Remarques</dt>
                <dd className="whitespace-pre-line text-slate-900">
                  {c.notes}
                </dd>
              </div>
            )}
          </dl>
        )}
        {!editing && !c.archived_at && (
          <div className="mt-4 border-t border-slate-100 pt-4">
            <DeleteButton
              variant="ghost"
              danger={false}
              label="Archiver ce client"
              confirmLabel="Archiver"
              title={`Archiver ${c.name} ?`}
              onConfirm={async () => {
                await api(`/crm/clients/${id}`, { method: "DELETE" });
                router.push("/crm/clients");
              }}
            >
              <p>
                Il quitte la liste. Ses devis, contrats et factures restent
                consultables, et vous pouvez le remettre à tout moment (onglet «
                Archivés »).
              </p>
            </DeleteButton>
          </div>
        )}
      </Card>

      <div className="grid gap-6 @[45rem]/page:grid-cols-2">
        <LinesCard<CrmContact>
          title="Contacts"
          idPrefix="contact"
          items={c.contacts}
          fields={CONTACT_FIELDS}
          describe={(x) =>
            [x.role, x.email, x.phone].filter(Boolean).join(" · ") || "—"
          }
          addPath={`/crm/clients/${c.id}/contacts`}
          itemPath={(cid) => `/crm/contacts/${cid}`}
          addLabel="Ajouter un contact"
          emptyText="Aucun contact : ajoutez la personne à qui vous envoyez vos devis."
          onChanged={client.reload}
        />
        <LinesCard<CrmSite>
          title="Adresses d'intervention"
          idPrefix="site"
          items={c.sites}
          fields={SITE_FIELDS}
          describe={(x) =>
            joinAddress(x.address_line, x.postal_code, x.city) || "—"
          }
          addPath={`/crm/clients/${c.id}/sites`}
          itemPath={(sid) => `/crm/sites/${sid}`}
          addLabel="Ajouter une adresse"
          emptyText="Aucune adresse : ajoutez les lieux où vous intervenez pour ce client."
          onChanged={client.reload}
        />
      </div>

      <PricesOnly>
        <InvoicesCard
          query={`client_id=${c.id}`}
          empty="Aucune facture pour ce client."
          actions={
            <Link
              href={`/crm/factures/nouvelle?client=${c.id}`}
              className="rounded-md bg-white px-3 py-1.5 text-sm font-semibold text-brand-navy ring-1 ring-inset ring-slate-400 hover:bg-slate-50"
            >
              Nouvelle facture
            </Link>
          }
        />
      </PricesOnly>

      <NotesCard clientId={c.id} onChanged={client.reload} />
      <HistoryCard items={c.history} onChanged={client.reload} />
    </div>
  );
}
