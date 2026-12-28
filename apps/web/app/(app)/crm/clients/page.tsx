"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { ClientForm } from "@/components/crm/client-form";
import { useSeesPrices } from "@/components/prices-only";
import { ExcelImport, TemplateLink } from "@/components/profile/excel-import";
import { ListFilterBar, useListFilters } from "@/components/crm/list-filters";
import { RestoreButton } from "@/components/crm/archives";
import {
  Alert,
  Button,
  Card,
  Empty,
  Loading,
  PageTitle,
  tableHead,
  tableRow,
} from "@/components/ui";
import { CLIENT_FILTERS, KIND_LABELS, clientsPath } from "@/lib/crm";
import { formatCents } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { isNarrowed } from "@/lib/list-filters";
import type { CrmClientItem } from "@/lib/types";

const GRID =
  "@2xl/page:grid-cols-3 @5xl/page:grid-cols-[minmax(0,1fr)_8rem_8rem_5rem_5rem_7rem_7rem_7rem]";
const GRID_WITHOUT_PRICES =
  "@2xl/page:grid-cols-3 @5xl/page:grid-cols-[minmax(0,1fr)_10rem_10rem_7rem_7rem]";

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
  const seesPrices = useSeesPrices();
  const grid = seesPrices ? GRID : GRID_WITHOUT_PRICES;
  const router = useRouter();
  const params = useSearchParams();
  const [filters, setFilters] = useListFilters(CLIENT_FILTERS, "tous");
  const [panel, setPanel] = useState(() => panelFrom(params));
  const clients = useApi<CrmClientItem[]>(clientsPath(filters));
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

      <ListFilterBar
        label="Filtrer les clients"
        options={CLIENT_FILTERS}
        value={filters}
        onChange={setFilters}
        search={{
          label: "Rechercher un client",
          placeholder: "Nom, ville, SIRET, contact…",
        }}
      />

      {clients.error && <Alert tone="danger">{clients.error}</Alert>}
      {!clients.data ? (
        <Loading />
      ) : clients.data.length === 0 ? (
        <Empty>
          {isNarrowed(filters)
            ? "Aucun client ne correspond à cette recherche."
            : filters.filter === "tous"
              ? "Ajoutez votre premier client ou importez votre liste."
              : filters.filter === "archives"
                ? "Aucun client archivé."
                : "Aucun client ici."}
        </Empty>
      ) : (
        <Card
          title={`${filters.filter === "archives" ? "Clients archivés" : "Mes clients"} (${clients.data.length})`}
          color="green"
          icon="clients"
          flush
        >
          <div
            aria-hidden="true"
            className={`hidden gap-x-4 px-5 py-2 @5xl/page:grid ${grid} ${tableHead}`}
          >
            <span>Client</span>
            <span>Ville</span>
            <span>Téléphone</span>
            <span className="text-right">Devis en cours</span>
            <span className="text-right">Contrats actifs</span>
            {seesPrices && (
              <>
                <span className="text-right">Signé HT</span>
                <span className="text-right">Facturé sur 12 mois</span>
                <span className="text-right">À encaisser</span>
              </>
            )}
          </div>
          <ul>
            {clients.data.map((c) => (
              <li
                key={c.id}
                className={`grid gap-x-4 gap-y-1 px-5 py-3 @5xl/page:items-center ${grid} ${tableRow}`}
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
                  {filters.filter === "archives" && (
                    <div className="mt-2">
                      <RestoreButton
                        path={`/crm/clients/${c.id}`}
                        name={c.name}
                        onRestored={clients.reload}
                      />
                    </div>
                  )}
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
                <p className="text-sm text-slate-800 @5xl/page:text-right">
                  <span className="@5xl/page:hidden">Devis en cours : </span>
                  {c.open_quotes}
                </p>
                <p className="text-sm text-slate-800 @5xl/page:text-right">
                  <span className="@5xl/page:hidden">Contrats actifs : </span>
                  {c.active_contracts}
                </p>
                {seesPrices && (
                  <>
                    <p className="text-sm font-semibold text-slate-900 @5xl/page:text-right">
                      <span className="font-normal @5xl/page:hidden">
                        Signé HT :{" "}
                      </span>
                      {formatCents(c.signed_ht_cents)}
                    </p>
                    <p className="text-sm text-slate-800 @5xl/page:text-right">
                      <span className="@5xl/page:hidden">
                        Facturé sur 12 mois :{" "}
                      </span>
                      {formatCents(c.invoiced_12m_ht_cents)}
                    </p>
                    <p
                      className={`text-sm @5xl/page:text-right ${c.to_collect_ttc_cents ? "font-semibold text-slate-900" : "text-slate-800"}`}
                    >
                      <span className="font-normal @5xl/page:hidden">
                        À encaisser :{" "}
                      </span>
                      {c.to_collect_ttc_cents
                        ? formatCents(c.to_collect_ttc_cents)
                        : "—"}
                    </p>
                  </>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
