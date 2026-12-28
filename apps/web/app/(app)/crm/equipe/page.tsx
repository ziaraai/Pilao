"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { AgentLinkPanel } from "@/components/crm/agent-link";
import { PayrollPanel } from "@/components/crm/payroll";
import { AgentForm } from "@/components/crm/team-forms";
import { useSeesPrices } from "@/components/prices-only";
import { Archives } from "@/components/crm/archives";
import { DeleteButton } from "@/components/delete-button";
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
import { api } from "@/lib/api";
import { formatCents } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { CrmAgent } from "@/lib/types";

const AGENT_GRID =
  "@2xl/page:grid-cols-3 @[60rem]/page:grid-cols-[minmax(0,1fr)_10rem_9rem_8rem_5rem_minmax(0,14rem)]";
const AGENT_GRID_WITHOUT_PRICES =
  "@2xl/page:grid-cols-3 @[60rem]/page:grid-cols-[minmax(0,1fr)_10rem_9rem_5rem_minmax(0,14rem)]";

type Tab = "agents" | "heures";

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
  const tab: Tab = asked === "heures" ? asked : "agents";
  useEffect(() => {
    // lot 4: the products moved to the Stock page
    if (asked === "produits") router.replace("/crm/stock");
  }, [asked, router]);
  const choose = (t: Tab) =>
    router.replace(t === "agents" ? "/crm/equipe" : `/crm/equipe?onglet=${t}`, {
      scroll: false,
    });

  return (
    <div className="space-y-6">
      <PageTitle
        title="Équipe"
        subtitle="Vos agents, leur lien personnel pour pointer sur le téléphone et les heures du mois pour la paie. Les produits sont dans Stock."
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
      {tab === "agents" ? <Agents /> : <PayrollPanel />}
    </div>
  );
}

function Agents() {
  const seesPrices = useSeesPrices();
  const grid = seesPrices ? AGENT_GRID : AGENT_GRID_WITHOUT_PRICES;
  const agents = useApi<CrmAgent[]>("/crm/agents");
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<{
    id: string;
    what: "edit" | "link";
  } | null>(null);

  const toggle = (id: string, what: "edit" | "link") =>
    setOpen((o) => (o?.id === id && o.what === what ? null : { id, what }));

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
      {agents.error && <Alert tone="danger">{agents.error}</Alert>}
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
            className={`hidden gap-x-4 px-5 py-2 @[60rem]/page:grid ${grid} ${tableHead}`}
          >
            <span>Agent</span>
            <span>Qualification</span>
            <span>Téléphone</span>
            {seesPrices && <span className="text-right">Coût horaire</span>}
            <span>Lien</span>
            <span />
          </div>
          <ul>
            {agents.data.map((a) => (
              <li key={a.id} className={tableRow}>
                <div
                  className={`grid gap-x-4 gap-y-1 px-5 py-3 @[60rem]/page:items-center ${grid}`}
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
                  {seesPrices && (
                    <p className="text-sm text-slate-800 @[60rem]/page:text-right">
                      <span className="@[60rem]/page:hidden">
                        Coût horaire :{" "}
                      </span>
                      {a.hourly_cost_cents !== null ? (
                        formatCents(a.hourly_cost_cents)
                      ) : (
                        <span className="text-slate-500">coût chargé</span>
                      )}
                    </p>
                  )}
                  <p className="text-sm">
                    <span className="@[60rem]/page:hidden">Lien : </span>
                    {a.has_link ? (
                      <Badge tone="ok">Actif</Badge>
                    ) : (
                      <Badge>Aucun</Badge>
                    )}
                  </p>
                  <div className="flex flex-wrap gap-2 @[60rem]/page:justify-end">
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
                    <DeleteButton
                      variant="ghost"
                      danger={false}
                      label="Archiver"
                      title={`Archiver ${a.name} ?`}
                      onConfirm={async () => {
                        await api(`/crm/agents/${a.id}`, { method: "DELETE" });
                        setOpen(null);
                        agents.reload();
                      }}
                    >
                      <p>
                        Son lien est coupé et ses passages à venir n&apos;ont
                        plus d&apos;agent. Ses heures restent, et vous pouvez le
                        remettre plus tard (« Agents archivés », sous la liste).
                      </p>
                    </DeleteButton>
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
      {agents.data && (
        <Archives
          id="agents-archives"
          path="/crm/agents"
          title="Agents archivés"
          note="Une fois remis, donnez-leur un nouveau lien : l'ancien reste coupé."
          version={agents.data.length}
          onRestored={agents.reload}
        />
      )}
    </div>
  );
}
