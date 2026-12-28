"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense } from "react";

import { ProjectStatusBadge } from "@/components/crm/project-badge";
import {
  ListFilterBar,
  NothingFound,
  useListFilters,
} from "@/components/crm/list-filters";
import { ProjectMenu } from "@/components/crm/project-menu";
import { ListHead, ListRow, RowTitle } from "@/components/list-row";
import { useNotice } from "@/components/notice";
import { useSeesPrices } from "@/components/prices-only";
import { Alert, Card, Loading, PageTitle } from "@/components/ui";
import {
  PROJECT_FILTERS,
  dayText,
  durationText,
  projectsPath,
} from "@/lib/crm-execution";
import { useApi } from "@/lib/hooks";
import type { CrmProjects } from "@/lib/types";

const GRID =
  "@[45rem]/page:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_9rem_6rem_6rem_2.5rem]";

export default function ProjectsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Projects />
    </Suspense>
  );
}

function Projects() {
  const seesPrices = useSeesPrices();
  const router = useRouter();
  const [notify, notice] = useNotice();
  const [filters, setFilters] = useListFilters(PROJECT_FILTERS, "en-cours");
  const projects = useApi<CrmProjects>(projectsPath(filters));
  const items = projects.data?.items;

  return (
    <div className="space-y-6">
      <PageTitle
        title="Chantiers"
        subtitle={`Les travaux ponctuels : une ou plusieurs dates, les heures pointées${seesPrices ? ", la marge réelle" : ""}.`}
        icon="projects"
        color="green"
        actions={
          <Link
            href="/crm/chantiers/nouveau"
            className="inline-flex items-center rounded-md bg-brand-navy px-3.5 py-2 text-sm font-semibold text-white hover:bg-[#0a2a63]"
          >
            Nouveau chantier
          </Link>
        }
      />
      <ListFilterBar
        label="Filtrer les chantiers"
        options={PROJECT_FILTERS}
        value={filters}
        onChange={setFilters}
        search={{
          label: "Rechercher un chantier",
          placeholder: "Client, objet, adresse…",
        }}
        dates="Date des passages"
      />
      {projects.error && <Alert tone="danger">{projects.error}</Alert>}
      {!items ? (
        <Loading />
      ) : items.length === 0 ? (
        <NothingFound
          value={filters}
          all="tous"
          onChange={setFilters}
          nothing="Aucun chantier ne correspond à cette recherche."
        >
          {filters.filter === "tous"
            ? `Aucun chantier. Créez-en un${seesPrices ? ", ou « Planifier le chantier » depuis un devis accepté" : ""}.`
            : filters.filter === "en-cours"
              ? `Aucun chantier en cours. Créez-en un${seesPrices ? ", ou « Planifier le chantier » depuis un devis accepté" : ""} ; les chantiers terminés sont dans leur onglet.`
              : "Aucun chantier dans cette liste."}
        </NothingFound>
      ) : (
        <Card
          title={`Chantiers (${items.length})`}
          color="green"
          icon="projects"
          flush
        >
          <ListHead grid={GRID} wide="45rem">
            <span>Objet</span>
            <span>Client</span>
            <span>Prochaine date</span>
            <span className="text-right">Heures pointées</span>
            <span>État</span>
          </ListHead>
          <ul>
            {items.map((p) => (
              <ListRow
                key={p.id}
                grid={GRID}
                wide="45rem"
                menu={
                  <ProjectMenu
                    project={p}
                    onEdit={() =>
                      router.push(`/crm/chantiers/${p.id}?modifier=1`)
                    }
                    onDeleted={() => {
                      projects.reload();
                      notify({ text: `« ${p.title} » est supprimé.` });
                    }}
                    onChanged={projects.reload}
                    onNotice={notify}
                  />
                }
              >
                <div className="min-w-0">
                  <RowTitle href={`/crm/chantiers/${p.id}`}>{p.title}</RowTitle>
                </div>
                <p className="text-sm text-slate-800">{p.client_name}</p>
                <p className="text-sm text-slate-800">
                  <span className="@[45rem]/page:hidden">
                    Prochaine date :{" "}
                  </span>
                  {p.next_day ? dayText(p.next_day) : "—"}
                </p>
                <p className="text-sm text-slate-800 @[45rem]/page:text-right">
                  <span className="@[45rem]/page:hidden">
                    Heures pointées :{" "}
                  </span>
                  {durationText(p.worked_minutes)}
                </p>
                <p>
                  <ProjectStatusBadge status={p.status} />
                </p>
              </ListRow>
            ))}
          </ul>
        </Card>
      )}
      {notice}
    </div>
  );
}
