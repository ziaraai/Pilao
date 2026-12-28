"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { RestoreButton } from "@/components/crm/archives";
import { ClientForm } from "@/components/crm/client-form";
import { useSeesPrices } from "@/components/prices-only";
import { ExcelImport, TemplateLink } from "@/components/profile/excel-import";
import { ClientMenu } from "@/components/crm/client-menu";
import {
  ListFilterBar,
  NothingFound,
  useListFilters,
} from "@/components/crm/list-filters";
import {
  ListHead,
  ListRow,
  RowOwn,
  RowCell,
  RowTitle,
} from "@/components/list-row";
import { useNotice } from "@/components/notice";
import { Alert, Button, Card, Loading, PageTitle } from "@/components/ui";
import { CLIENT_FILTERS, KIND_LABELS, clientsPath } from "@/lib/crm";
import { formatCents } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { CrmClientItem } from "@/lib/types";

const GRID =
  "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[minmax(0,1fr)_9rem_6rem_7.5rem_7rem_7rem_2.5rem]";
const GRID_WITHOUT_PRICES =
  "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[minmax(0,1fr)_14rem_10rem_2.5rem]";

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
  const [notify, notice] = useNotice();
  const archived = filters.filter === "archives";
  const [panel, setPanel] = useState(() => panelFrom(params));
  const clients = useApi<CrmClientItem[]>(clientsPath(filters));
  const toggle = (p: "new" | "import") =>
    setPanel((current) => (current === p ? "none" : p));

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <PageTitle
        title="Clients"
        intro="Vos clients, leurs contacts et adresses d'intervention, leurs devis et contrats."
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
        <NothingFound
          value={filters}
          all="tous"
          onChange={setFilters}
          nothing="Aucun client ne correspond à cette recherche."
        >
          {filters.filter === "tous"
            ? "Ajoutez votre premier client ou importez votre liste."
            : archived
              ? "Aucun client archivé."
              : "Aucun client ici."}
        </NothingFound>
      ) : (
        <Card
          title={`${archived ? "Clients archivés" : "Mes clients"} (${clients.data.length})`}
          color="green"
          icon="clients"
          flush
        >
          <ListHead grid={grid} wide="58rem">
            <span>Client</span>
            <span>Ville et téléphone</span>
            <span>En cours</span>
            {seesPrices && (
              <>
                <span className="text-right">Signé HT</span>
                <span className="text-right">Facturé sur 12 mois</span>
                <span className="text-right">À encaisser</span>
              </>
            )}
          </ListHead>
          <ul>
            {clients.data.map((c) => (
              <ListRow
                key={c.id}
                grid={grid}
                wide="58rem"
                menu={
                  <ClientMenu
                    client={c}
                    archived={archived}
                    onEdit={() =>
                      router.push(`/crm/clients/${c.id}?modifier=1`)
                    }
                    onChanged={clients.reload}
                    onNotice={notify}
                  />
                }
              >
                <RowCell at="title">
                  <RowTitle href={`/crm/clients/${c.id}`}>{c.name}</RowTitle>
                  <p className="text-xs text-slate-600">
                    {KIND_LABELS[c.kind]}
                  </p>
                  {archived && (
                    <RowOwn>
                      <RestoreButton
                        path={`/crm/clients/${c.id}`}
                        name={c.name}
                        onRestored={() => {
                          clients.reload();
                          notify({
                            text: `« ${c.name} » est de nouveau dans vos clients.`,
                          });
                        }}
                      />
                    </RowOwn>
                  )}
                </RowCell>
                <RowCell
                  at="line"
                  none={!c.city && !c.phone}
                  className="flex gap-x-3 text-sm text-slate-800 @2xl/page:block"
                >
                  {c.city && <p className="truncate">{c.city}</p>}
                  {c.phone && (
                    <RowOwn>
                      <a
                        href={`tel:${c.phone}`}
                        className="whitespace-nowrap underline"
                      >
                        {c.phone}
                      </a>
                    </RowOwn>
                  )}
                </RowCell>
                <RowCell
                  at="fact"
                  none={!c.open_quotes && !c.active_contracts}
                  className="flex gap-x-3 text-sm text-slate-800 @2xl/page:block"
                >
                  {c.open_quotes > 0 && <p>{c.open_quotes} devis</p>}
                  {c.active_contracts > 0 && (
                    <p>
                      {c.active_contracts} contrat
                      {c.active_contracts > 1 ? "s" : ""}
                    </p>
                  )}
                </RowCell>
                {seesPrices && (
                  <>
                    <RowCell
                      at="fact"
                      label="Signé HT"
                      right
                      none={!c.signed_ht_cents}
                      className="text-sm font-semibold text-slate-900"
                    >
                      {formatCents(c.signed_ht_cents)}
                    </RowCell>
                    <RowCell
                      at="fact"
                      label="Facturé sur 12 mois"
                      right
                      className="hidden text-sm text-slate-800 @2xl/page:block"
                    >
                      {formatCents(c.invoiced_12m_ht_cents)}
                    </RowCell>
                    <RowCell
                      at="fact"
                      label="À encaisser"
                      right
                      none={!c.to_collect_ttc_cents}
                      className="text-sm font-semibold text-slate-900"
                    >
                      {formatCents(c.to_collect_ttc_cents)}
                    </RowCell>
                  </>
                )}
              </ListRow>
            ))}
          </ul>
        </Card>
      )}
      {notice}
    </div>
  );
}
