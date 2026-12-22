"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { ProjectFiguresCard } from "@/components/crm/follow-up";
import { PickItemsCard } from "@/components/crm/pick-items";
import {
  InvoicesCard,
  ProjectTimeWindow,
} from "@/components/crm/invoice-cards";
import { ProjectStatusBadge } from "@/components/crm/project-badge";
import { ProjectForm } from "@/components/crm/project-form";
import { ProjectOrdersCard } from "@/components/crm/project-orders";
import { QuoteBillingWindow } from "@/components/crm/quote-billing";
import { VisitForm } from "@/components/crm/visit-form";
import { VisitList } from "@/components/crm/visit-list";
import { PricesOnly, useSeesPrices } from "@/components/prices-only";
import { Alert, Button, Card, Loading, PageTitle } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { CrmAgent, CrmProject, QuoteBilling } from "@/lib/types";

/** « Facturer » a work: by its quote (acompte, situation, solde) when it has one, and always
 * « Au temps passé » (the hours clocked and the products used). */
function ProjectInvoices({ project }: { project: CrmProject }) {
  const [open, setOpen] = useState<"quote" | "time" | null>(null);
  const billing = useApi<QuoteBilling>(
    project.quote_id ? `/crm/quotes/${project.quote_id}/billing` : null,
  );
  const byQuote = billing.data?.agreed_cents != null;
  return (
    <InvoicesCard
      query={`project_id=${project.id}`}
      empty="Aucune facture sur ce chantier."
      actions={
        <div className="flex flex-wrap gap-2">
          {byQuote && (
            <Button onClick={() => setOpen("quote")}>Facturer le devis</Button>
          )}
          <Button
            variant={byQuote ? "secondary" : "primary"}
            onClick={() => setOpen("time")}
          >
            Au temps passé
          </Button>
        </div>
      }
    >
      {open === "quote" && project.quote_id && billing.data && (
        <QuoteBillingWindow
          quoteId={project.quote_id}
          billing={billing.data}
          onClose={() => setOpen(null)}
        />
      )}
      {open === "time" && (
        <ProjectTimeWindow
          projectId={project.id}
          onClose={() => setOpen(null)}
        />
      )}
    </InvoicesCard>
  );
}

export default function ProjectPage() {
  const { id } = useParams<{ id: string }>();
  const project = useApi<CrmProject>(`/crm/projects/${id}`);
  const agents = useApi<CrmAgent[]>("/crm/agents");
  const [panel, setPanel] = useState<"none" | "edit" | "date">("none");
  const [figures, setFigures] = useState(0);
  const seesPrices = useSeesPrices();
  const close = useAction();

  if (project.error && !project.data)
    return <Alert tone="danger">{project.error}</Alert>;
  const p = project.data;
  if (!p) return <Loading />;
  const open = p.status === "planned" || p.status === "in_progress";

  async function end(how: "finish" | "cancel") {
    const ask =
      how === "finish"
        ? "Terminer le chantier ? Les dates pointées sont marquées faites, les autres sont annulées."
        : "Annuler le chantier ? Ses dates à venir sont annulées.";
    if (!window.confirm(ask)) return;
    const next = await close.run(() =>
      api<CrmProject>(`/crm/projects/${id}/${how}`, { method: "POST" }),
    );
    if (next) {
      project.setData(next);
      setFigures((n) => n + 1);
    }
  }

  return (
    <div className="space-y-6">
      <p>
        <Link
          href="/crm/chantiers"
          className="text-sm text-brand-navy underline"
        >
          ← Tous les chantiers
        </Link>
      </p>
      <PageTitle
        title={p.title}
        subtitle={`${p.client_name}${p.site_name ? ` — ${p.site_name}` : ""}`}
        icon="projects"
        color="green"
        actions={
          <Link
            href={`/crm/clients/${p.client_id}`}
            className="text-sm font-semibold text-brand-navy underline"
          >
            Fiche du client
          </Link>
        }
      />
      <Card
        title="Le chantier"
        color="green"
        actions={
          panel !== "edit" && (
            <Button variant="secondary" onClick={() => setPanel("edit")}>
              Modifier
            </Button>
          )
        }
      >
        {panel === "edit" ? (
          <ProjectForm
            project={p}
            onSaved={(next) => {
              project.setData(next);
              setPanel("none");
            }}
            onCancel={() => setPanel("none")}
          />
        ) : (
          <div className="space-y-3 text-sm">
            <ProjectStatusBadge status={p.status} />
            <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-[auto_1fr]">
              <dt className="text-slate-600">Adresse d&apos;intervention</dt>
              <dd>{p.site_name ?? "Celle du client"}</dd>
              {p.notes && (
                <>
                  <dt className="text-slate-600">Notes</dt>
                  <dd className="whitespace-pre-line">{p.notes}</dd>
                </>
              )}
            </dl>
            {p.quote_id && seesPrices && (
              <p className="text-slate-700">
                Vient{" "}
                <Link
                  href={`/crm/devis/${p.quote_id}`}
                  className="text-brand-navy underline"
                >
                  du devis accepté
                </Link>
                .
              </p>
            )}
            {close.error && <Alert tone="danger">{close.error}</Alert>}
            {open && (
              <div className="flex flex-wrap gap-2 pt-1">
                <Button busy={close.busy} onClick={() => end("finish")}>
                  Terminer le chantier
                </Button>
                <Button
                  variant="danger"
                  disabled={close.busy}
                  onClick={() => end("cancel")}
                >
                  Annuler le chantier
                </Button>
              </div>
            )}
          </div>
        )}
      </Card>
      <Card
        title="Dates"
        color="green"
        icon="planning"
        actions={
          open &&
          panel !== "date" && (
            <Button variant="secondary" onClick={() => setPanel("date")}>
              Ajouter une date
            </Button>
          )
        }
      >
        <div className="space-y-4">
          {panel === "date" && agents.data && (
            <div className="rounded-md bg-slate-50 p-4">
              <VisitForm
                path={`/crm/projects/${id}/visits`}
                agents={agents.data}
                onSaved={() => {
                  setPanel("none");
                  project.reload();
                }}
                onCancel={() => setPanel("none")}
              />
            </div>
          )}
          <VisitList
            visits={p.visits}
            empty={
              open
                ? "Aucune date : ajoutez le ou les jours du chantier."
                : "Aucune date."
            }
          />
        </div>
      </Card>
      <PickItemsCard projectId={p.id} />
      <ProjectFiguresCard key={figures} projectId={p.id} />
      <PricesOnly>
        <ProjectOrdersCard projectId={p.id} />
        <ProjectInvoices project={p} />
      </PricesOnly>
    </div>
  );
}
