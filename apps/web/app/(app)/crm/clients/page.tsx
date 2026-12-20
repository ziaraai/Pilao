"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { ClientForm } from "@/components/crm/client-form";
import { ExcelImport, TemplateLink } from "@/components/profile/excel-import";
import {
  Alert,
  Button,
  Card,
  Empty,
  Input,
  Loading,
  PageTitle,
  tableHead,
  tableRow,
} from "@/components/ui";
import { CLIENT_FILTERS, KIND_LABELS, clientsPath } from "@/lib/crm";
import { formatCents } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { CrmClientItem } from "@/lib/types";

const GRID = "md:grid-cols-[minmax(0,1fr)_8rem_8rem_5rem_5rem_7rem_7rem_7rem]";

/** The panel open on arrival: the CRM's first steps link to « nouveau » and « importer ». */
function panelFrom(params: URLSearchParams): "none" | "new" | "import" {
  if (params.has("nouveau")) return "new";
  if (params.has("importer")) return "import";
  return "none";
}

export default function ClientsPage() {
  return (
    <Suspense>
      <Clients />
    </Suspense>
  );
}

function Clients() {
  const router = useRouter();
  const params = useSearchParams();
  const [filter, setFilter] = useState("tous");
  const [q, setQ] = useState("");
  const [panel, setPanel] = useState(() => panelFrom(params));
  const clients = useApi<CrmClientItem[]>(clientsPath(filter, q));
  const toggle = (p: "new" | "import") =>
    setPanel((current) => (current === p ? "none" : p));

  return (
    <div className="space-y-6">
      <PageTitle
        title="Clients"
        subtitle="Vos clients, leurs contacts et adresses d'intervention, leurs devis et contrats."
        icon="clients"
        color="green"
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              aria-expanded={panel === "new"}
              onClick={() => toggle("new")}
            >
              Nouveau client
            </Button>
            <Button
              variant="secondary"
              aria-expanded={panel === "import"}
              onClick={() => toggle("import")}
            >
              Importer mes clients
            </Button>
          </div>
        }
      />
      {panel === "new" && (
        <Card title="Nouveau client" color="green">
          <ClientForm
            onSaved={(c) => router.push(`/crm/clients/${c.id}`)}
            onCancel={() => setPanel("none")}
          />
        </Card>
      )}
      {panel === "import" && (
        <Card
          title="Importer mes clients"
          color="green"
          actions={<TemplateLink path="/crm/clients" />}
        >
          <ExcelImport
            id="clients-import"
            path="/crm/clients"
            what="client(s)"
            imported="importé(s)"
            accept=".xlsx,.csv"
            hint="Votre liste en Excel ou en CSV (colonnes Nom, SIRET, Contact, E-mail, Téléphone, Adresse, Code postal, Ville). Les clients déjà présents ne sont pas ajoutés deux fois."
            onImported={clients.reload}
          />
        </Card>
      )}

      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div
          role="group"
          aria-label="Filtrer les clients"
          className="flex flex-wrap gap-2"
        >
          {CLIENT_FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              aria-pressed={filter === f.id}
              onClick={() => setFilter(f.id)}
              className={`rounded-full px-3 py-1.5 text-sm font-medium ring-1 ring-inset ${filter === f.id ? "bg-brand-navy text-white ring-brand-navy" : "bg-white text-slate-800 ring-slate-300 hover:bg-slate-50"}`}
            >
              {f.label}
            </button>
          ))}
        </div>
        <label className="w-full md:w-72">
          <span className="sr-only">Rechercher un client</span>
          <Input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Rechercher (nom, ville, SIRET, contact)"
          />
        </label>
      </div>

      {clients.error && <Alert tone="danger">{clients.error}</Alert>}
      {!clients.data ? (
        <Loading />
      ) : clients.data.length === 0 ? (
        <Empty>
          {filter === "tous" && !q.trim()
            ? "Ajoutez votre premier client ou importez votre liste."
            : "Aucun client ne correspond à cette recherche."}
        </Empty>
      ) : (
        <Card
          title={`Mes clients (${clients.data.length})`}
          color="green"
          icon="clients"
          flush
        >
          <div
            aria-hidden="true"
            className={`hidden gap-x-4 px-5 py-2 md:grid ${GRID} ${tableHead}`}
          >
            <span>Client</span>
            <span>Ville</span>
            <span>Téléphone</span>
            <span className="text-right">Devis en cours</span>
            <span className="text-right">Contrats actifs</span>
            <span className="text-right">Signé HT</span>
            <span className="text-right">Facturé sur 12 mois</span>
            <span className="text-right">À encaisser</span>
          </div>
          <ul>
            {clients.data.map((c) => (
              <li
                key={c.id}
                className={`grid gap-x-4 gap-y-1 px-5 py-3 md:items-center ${GRID} ${tableRow}`}
              >
                <div className="min-w-0">
                  <Link
                    href={`/crm/clients/${c.id}`}
                    className="font-semibold text-brand-navy underline"
                  >
                    {c.name}
                  </Link>
                  <p className="text-xs text-slate-600">
                    {KIND_LABELS[c.kind]}
                  </p>
                </div>
                <p className="text-sm text-slate-800">{c.city ?? "—"}</p>
                <p className="text-sm text-slate-800">
                  {c.phone ? (
                    <a href={`tel:${c.phone}`} className="underline">
                      {c.phone}
                    </a>
                  ) : (
                    "—"
                  )}
                </p>
                <p className="text-sm text-slate-800 md:text-right">
                  <span className="md:hidden">Devis en cours : </span>
                  {c.open_quotes}
                </p>
                <p className="text-sm text-slate-800 md:text-right">
                  <span className="md:hidden">Contrats actifs : </span>
                  {c.active_contracts}
                </p>
                <p className="text-sm font-semibold text-slate-900 md:text-right">
                  <span className="font-normal md:hidden">Signé HT : </span>
                  {formatCents(c.signed_ht_cents)}
                </p>
                <p className="text-sm text-slate-800 md:text-right">
                  <span className="md:hidden">Facturé sur 12 mois : </span>
                  {formatCents(c.invoiced_12m_ht_cents)}
                </p>
                <p
                  className={`text-sm md:text-right ${c.to_collect_ttc_cents ? "font-semibold text-slate-900" : "text-slate-800"}`}
                >
                  <span className="font-normal md:hidden">À encaisser : </span>
                  {c.to_collect_ttc_cents
                    ? formatCents(c.to_collect_ttc_cents)
                    : "—"}
                </p>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
