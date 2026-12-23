"use client";

import Link from "next/link";
import { Suspense } from "react";

import { ProjectStatusBadge } from "@/components/crm/project-badge";
import { ListFilterBar, useListFilters } from "@/components/crm/list-filters";
import { useSeesPrices } from "@/components/prices-only";
import {
  Alert,
  Card,
  Empty,
  Loading,
  PageTitle,
  tableHead,
  tableRow,
} from "@/components/ui";
import {
  PROJECT_FILTERS,
  dayText,
  durationText,
  projectsPath,
} from "@/lib/crm-execution";
import { useApi } from "@/lib/hooks";
import { isNarrowed } from "@/lib/list-filters";
import type { CrmProjects } from "@/lib/types";

const GRID =
  "@[45rem]/page:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_9rem_7rem_6rem]";

export default function ProjectsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Projects />
    </Suspense>
  );
}

function Projects() {
  const seesPrices = useSeesPrices();
  const [filters, setFilters] = useListFilters(PROJECT_FILTERS, "tous");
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
        <Empty>
          {isNarrowed(filters)
            ? "Aucun chantier ne correspond à cette recherche."
            : filters.filter === "tous"
              ? `Aucun chantier. Créez-en un${seesPrices ? ", ou « Planifier le chantier » depuis un devis accepté" : ""}.`
              : "Aucun chantier dans cette liste."}
        </Empty>
      ) : (
        <Card
          title={`Chantiers (${items.length})`}
          color="green"
          icon="projects"
          flush
        >
          <div
            aria-hidden="true"
            className={`hidden gap-x-4 px-5 py-2 @[45rem]/page:grid ${GRID} ${tableHead}`}
          >
            <span>Client</span>
            <span>Objet</span>
            <span>Prochaine date</span>
            <span className="text-right">Heures pointées</span>
            <span>État</span>
          </div>
          <ul>
            {items.map((p) => (
              <li
                key={p.id}
                className={`grid gap-x-4 gap-y-1 px-5 py-3 @[45rem]/page:items-center ${GRID} ${tableRow}`}
              >
                <p className="text-sm text-slate-800">{p.client_name}</p>
                <Link
                  href={`/crm/chantiers/${p.id}`}
                  className="font-semibold text-brand-navy underline"
                >
                  {p.title}
                </Link>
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
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
