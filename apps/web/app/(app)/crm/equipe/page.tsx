"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { AgentLinkPanel } from "@/components/crm/agent-link";
import { PayrollPanel } from "@/components/crm/payroll";
import { AgentForm } from "@/components/crm/team-forms";
import { useSeesPrices } from "@/components/prices-only";
import { Archives } from "@/components/crm/archives";
import { useQuestion } from "@/components/dialog";
import { ListHead, ListRow, RowOwn, RowTitle } from "@/components/list-row";
import { useNotice } from "@/components/notice";
import { RowMenu } from "@/components/row-menu";
import {
  Alert,
  Badge,
  Button,
  Card,
  Empty,
  Loading,
  PageTitle,
} from "@/components/ui";
import { api } from "@/lib/api";
import { formatCents } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { CrmAgent } from "@/lib/types";

const AGENT_GRID =
  "@2xl/page:grid-cols-3 @[60rem]/page:grid-cols-[minmax(0,1fr)_11rem_9rem_8rem_8rem_2.5rem]";
const AGENT_GRID_WITHOUT_PRICES =
  "@2xl/page:grid-cols-3 @[60rem]/page:grid-cols-[minmax(0,1fr)_11rem_9rem_8rem_2.5rem]";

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
  const [ask, question] = useQuestion();
  const [notify, notice] = useNotice();

  /** Asked first: the link it cuts does not come back. */
  const archive = (a: CrmAgent) =>
    ask({
      title: `Archiver ${a.name} ?`,
      confirmLabel: "Archiver",
      danger: false,
      text: (
        <p>
          Son lien est coupé et ses passages à venir n&apos;ont plus
          d&apos;agent. Ses heures restent, et vous pouvez le remettre plus tard
          (« Agents archivés », sous la liste).
        </p>
      ),
      onConfirm: async () => {
        await api(`/crm/agents/${a.id}`, { method: "DELETE" });
        setOpen(null);
        agents.reload();
        notify({ text: `${a.name} est archivé.` });
      },
    });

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
          <ListHead grid={grid} wide="60rem">
            <span>Agent</span>
            <span>Qualification</span>
            <span>Téléphone</span>
            {seesPrices && <span className="text-right">Coût horaire</span>}
            <span>Lien</span>
          </ListHead>
          <ul>
            {agents.data.map((a) => (
              <ListRow
                key={a.id}
                grid={grid}
                wide="60rem"
                menu={
                  <RowMenu
                    label={`Actions sur ${a.name}`}
                    items={[
                      {
                        label: "Son lien pour pointer",
                        icon: "send",
                        onSelect: () => setOpen({ id: a.id, what: "link" }),
                      },
                      {
                        label: "Modifier",
                        icon: "compose",
                        onSelect: () => setOpen({ id: a.id, what: "edit" }),
                      },
                      {
                        label: "Archiver",
                        icon: "archive",
                        onSelect: () => archive(a),
                      },
                    ]}
                  />
                }
                below={
                  open?.id !== a.id ? null : open.what === "link" ? (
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
                  )
                }
              >
                <div className="min-w-0">
                  <RowTitle
                    onOpen={() => toggle(a.id, "edit")}
                    open={open?.id === a.id && open.what === "edit"}
                  >
                    {a.name}
                  </RowTitle>
                </div>
                <p className="text-sm text-slate-800">
                  {a.qualification ?? "—"}
                </p>
                <p className="text-sm text-slate-800">
                  {a.phone ? (
                    <RowOwn>
                      <a href={`tel:${a.phone}`} className="underline">
                        {a.phone}
                      </a>
                    </RowOwn>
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
                  <RowOwn>
                    <button
                      type="button"
                      aria-label={
                        a.has_link
                          ? `Lien de ${a.name}`
                          : `Créer le lien de ${a.name}`
                      }
                      aria-expanded={open?.id === a.id && open.what === "link"}
                      onClick={() => toggle(a.id, "link")}
                      className="font-semibold text-brand-navy underline-offset-2 hover:underline"
                    >
                      {a.has_link ? (
                        <Badge tone="ok">Actif</Badge>
                      ) : (
                        "Créer son lien"
                      )}
                    </button>
                  </RowOwn>
                </p>
              </ListRow>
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
      {question}
      {notice}
    </div>
  );
}
