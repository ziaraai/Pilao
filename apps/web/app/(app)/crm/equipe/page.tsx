"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { AgentLinkPanel } from "@/components/crm/agent-link";
import { PayrollPanel } from "@/components/crm/payroll";
import { AgentForm, ProductForm } from "@/components/crm/team-forms";
import {
  Alert,
  Badge,
  Button,
  Card,
  Empty,
  Loading,
  PageTitle,
  tableHead,
  tableRow,
} from "@/components/ui";
import { apiDone } from "@/lib/api";
import { formatCents } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import type { CrmAgent, CrmProduct } from "@/lib/types";

const AGENT_GRID =
  "md:grid-cols-[minmax(0,1fr)_10rem_9rem_8rem_5rem_minmax(0,16rem)]";
const PRODUCT_GRID = "md:grid-cols-[minmax(0,1fr)_8rem_9rem_minmax(0,12rem)]";

type Tab = "agents" | "produits" | "heures";

export default function TeamPage() {
  return (
    <Suspense>
      <Team />
    </Suspense>
  );
}

function Team() {
  const router = useRouter();
  const params = useSearchParams();
  const asked = params.get("onglet");
  const tab: Tab =
    asked === "produits" || asked === "heures" ? asked : "agents";
  const choose = (t: Tab) =>
    router.replace(t === "agents" ? "/crm/equipe" : `/crm/equipe?onglet=${t}`, {
      scroll: false,
    });

  return (
    <div className="space-y-6">
      <PageTitle
        title="Équipe"
        subtitle="Vos agents, leur lien personnel pour pointer sur le téléphone, les produits utilisés sur les passages et les heures du mois pour la paie."
        icon="team"
        color="green"
      />
      <div
        role="tablist"
        aria-label="Équipe"
        className="flex gap-2 border-b border-slate-300"
      >
        {(
          [
            ["agents", "Agents"],
            ["produits", "Produits"],
            ["heures", "Heures"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => choose(id)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-semibold ${tab === id ? "border-brand-navy text-brand-navy" : "border-transparent text-slate-600 hover:text-slate-900"}`}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === "agents" ? (
        <Agents />
      ) : tab === "produits" ? (
        <Products />
      ) : (
        <PayrollPanel />
      )}
    </div>
  );
}

function Agents() {
  const agents = useApi<CrmAgent[]>("/crm/agents");
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<{
    id: string;
    what: "edit" | "link";
  } | null>(null);
  const archive = useAction();

  const toggle = (id: string, what: "edit" | "link") =>
    setOpen((o) => (o?.id === id && o.what === what ? null : { id, what }));

  async function onArchive(a: CrmAgent) {
    if (
      !window.confirm(
        `Archiver ${a.name} ? Son lien est coupé et ses passages à venir n'ont plus d'agent.`,
      )
    )
      return;
    const done = await archive.run(() =>
      apiDone(`/crm/agents/${a.id}`, { method: "DELETE" }),
    );
    if (done) {
      setOpen(null);
      agents.reload();
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Button aria-expanded={adding} onClick={() => setAdding((v) => !v)}>
          Ajouter un agent
        </Button>
      </div>
      {adding && (
        <Card title="Nouvel agent" color="green">
          <AgentForm
            onSaved={(a) => {
              setAdding(false);
              setOpen({ id: a.id, what: "link" });
              agents.reload();
            }}
            onCancel={() => setAdding(false)}
          />
        </Card>
      )}
      {(agents.error || archive.error) && (
        <Alert tone="danger">{agents.error ?? archive.error}</Alert>
      )}
      {!agents.data ? (
        <Loading />
      ) : agents.data.length === 0 ? (
        <Empty>
          Ajoutez vos agents : chacun reçoit un lien pour voir ses passages et
          pointer depuis son téléphone.
        </Empty>
      ) : (
        <Card
          title={`Agents (${agents.data.length})`}
          color="green"
          icon="team"
          flush
        >
          <div
            aria-hidden="true"
            className={`hidden gap-x-4 px-5 py-2 md:grid ${AGENT_GRID} ${tableHead}`}
          >
            <span>Agent</span>
            <span>Qualification</span>
            <span>Téléphone</span>
            <span className="text-right">Coût horaire</span>
            <span>Lien</span>
            <span />
          </div>
          <ul>
            {agents.data.map((a) => (
              <li key={a.id} className={tableRow}>
                <div
                  className={`grid gap-x-4 gap-y-1 px-5 py-3 md:items-center ${AGENT_GRID}`}
                >
                  <p className="font-semibold text-slate-900">{a.name}</p>
                  <p className="text-sm text-slate-800">
                    {a.qualification ?? "—"}
                  </p>
                  <p className="text-sm text-slate-800">
                    {a.phone ? (
                      <a href={`tel:${a.phone}`} className="underline">
                        {a.phone}
                      </a>
                    ) : (
                      "—"
                    )}
                  </p>
                  <p className="text-sm text-slate-800 md:text-right">
                    <span className="md:hidden">Coût horaire : </span>
                    {a.hourly_cost_cents !== null ? (
                      formatCents(a.hourly_cost_cents)
                    ) : (
                      <span className="text-slate-500">coût chargé</span>
                    )}
                  </p>
                  <p className="text-sm">
                    <span className="md:hidden">Lien : </span>
                    {a.has_link ? (
                      <Badge tone="ok">Actif</Badge>
                    ) : (
                      <Badge>Aucun</Badge>
                    )}
                  </p>
                  <div className="flex flex-wrap gap-2 md:justify-end">
                    <Button
                      variant="secondary"
                      aria-expanded={open?.id === a.id && open.what === "link"}
                      onClick={() => toggle(a.id, "link")}
                    >
                      Lien
                    </Button>
                    <Button
                      variant="ghost"
                      aria-expanded={open?.id === a.id && open.what === "edit"}
                      onClick={() => toggle(a.id, "edit")}
                    >
                      Modifier
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={() => onArchive(a)}
                      disabled={archive.busy}
                    >
                      Archiver
                    </Button>
                  </div>
                </div>
                {open?.id === a.id && (
                  <div className="px-5 pb-4">
                    {open.what === "link" ? (
                      <AgentLinkPanel agent={a} onChange={agents.reload} />
                    ) : (
                      <AgentForm
                        agent={a}
                        onSaved={() => {
                          setOpen(null);
                          agents.reload();
                        }}
                        onCancel={() => setOpen(null)}
                      />
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

function Products() {
  const products = useApi<CrmProduct[]>("/crm/products");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const archive = useAction();

  async function onArchive(p: CrmProduct) {
    if (
      !window.confirm(
        `Archiver « ${p.name} » ? Les quantités déjà saisies restent comptées.`,
      )
    )
      return;
    const done = await archive.run(() =>
      apiDone(`/crm/products/${p.id}`, { method: "DELETE" }),
    );
    if (done) products.reload();
  }

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Button aria-expanded={adding} onClick={() => setAdding((v) => !v)}>
          Ajouter un produit
        </Button>
      </div>
      {adding && (
        <Card title="Nouveau produit" color="green">
          <ProductForm
            onSaved={() => {
              setAdding(false);
              products.reload();
            }}
            onCancel={() => setAdding(false)}
          />
        </Card>
      )}
      {(products.error || archive.error) && (
        <Alert tone="danger">{products.error ?? archive.error}</Alert>
      )}
      {!products.data ? (
        <Loading />
      ) : products.data.length === 0 ? (
        <Empty>
          Ajoutez les produits que vos agents utilisent (détergent, sacs,
          papier) : leur coût entre dans la marge réelle.
        </Empty>
      ) : (
        <Card title={`Produits (${products.data.length})`} color="green" flush>
          <div
            aria-hidden="true"
            className={`hidden gap-x-4 px-5 py-2 md:grid ${PRODUCT_GRID} ${tableHead}`}
          >
            <span>Produit</span>
            <span>Unité</span>
            <span className="text-right">Coût unitaire HT</span>
            <span />
          </div>
          <ul>
            {products.data.map((p) => (
              <li key={p.id} className={tableRow}>
                <div
                  className={`grid gap-x-4 gap-y-1 px-5 py-3 md:items-center ${PRODUCT_GRID}`}
                >
                  <p className="font-semibold text-slate-900">{p.name}</p>
                  <p className="text-sm text-slate-800">{p.unit}</p>
                  <p className="text-sm text-slate-800 md:text-right">
                    <span className="md:hidden">Coût unitaire HT : </span>
                    {formatCents(p.cost_cents)}
                  </p>
                  <div className="flex flex-wrap gap-2 md:justify-end">
                    <Button
                      variant="ghost"
                      aria-expanded={editing === p.id}
                      onClick={() =>
                        setEditing((e) => (e === p.id ? null : p.id))
                      }
                    >
                      Modifier
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={() => onArchive(p)}
                      disabled={archive.busy}
                    >
                      Archiver
                    </Button>
                  </div>
                </div>
                {editing === p.id && (
                  <div className="px-5 pb-4">
                    <ProductForm
                      product={p}
                      onSaved={() => {
                        setEditing(null);
                        products.reload();
                      }}
                      onCancel={() => setEditing(null)}
                    />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
