"use client";

import { useState } from "react";

import { SendLink } from "@/components/crm/send-link";
import { useQuestion } from "@/components/dialog";
import { Alert, Button } from "@/components/ui";
import { api, apiDone } from "@/lib/api";
import { agentMessage } from "@/lib/crm-execution";
import { formatDateTime } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { CrmAgent } from "@/lib/types";

/** The agent's personal link: made here, shown once (only its trace is kept), sent by SMS or
 * WhatsApp, replaced when lost, cut when the person leaves. */
export function AgentLinkPanel({
  agent,
  onChange,
}: {
  agent: CrmAgent;
  onChange: () => void;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const [ask, question] = useQuestion();
  const action = useAction();

  const replace = () =>
    ask({
      title: `Faire un nouveau lien pour ${agent.name} ?`,
      confirmLabel: "Faire un nouveau lien",
      danger: false,
      text: "L'ancien lien ne marchera plus.",
      onConfirm: make,
    });

  async function make() {
    const res = await action.run(() =>
      api<{ url: string }>(`/crm/agents/${agent.id}/link`, { method: "POST" }),
    );
    if (res) {
      setUrl(res.url);
      onChange();
    }
  }

  const cut = () =>
    ask({
      title: `Couper le lien de ${agent.name} ?`,
      confirmLabel: "Couper le lien",
      text: "Sa page ne s'ouvrira plus.",
      onConfirm: async () => {
        await apiDone(`/crm/agents/${agent.id}/link`, { method: "DELETE" });
        setUrl(null);
        onChange();
      },
    });

  return (
    <div className="space-y-3 rounded-md bg-slate-50 p-4 text-sm">
      <p className="text-slate-700">
        Le lien ouvre la page de l&apos;agent sur son téléphone, sans
        application ni mot de passe. Il n&apos;y voit que ses passages, jamais
        un prix.
      </p>
      {action.error && <Alert tone="danger">{action.error}</Alert>}
      {url ? (
        <div className="space-y-2">
          <p className="font-semibold text-slate-900">
            Le lien de {agent.name} (affiché une seule fois) :
          </p>
          <p className="break-all rounded bg-white px-3 py-2 font-mono text-xs ring-1 ring-slate-300">
            {url}
          </p>
          <SendLink
            key={url}
            url={url}
            message={agentMessage(agent.name, url)}
            phone={agent.phone}
          />
        </div>
      ) : agent.has_link ? (
        <p className="text-slate-700">
          Lien actif depuis le {formatDateTime(agent.link_created_at)}. Lien
          perdu ? Faites-en un nouveau : l&apos;ancien lien ne marchera plus.
        </p>
      ) : (
        <p className="text-slate-700">Aucun lien pour le moment.</p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          onClick={agent.has_link && !url ? replace : make}
          busy={action.busy}
        >
          {agent.has_link || url ? "Nouveau lien" : "Créer le lien"}
        </Button>
        {(agent.has_link || url) && (
          <Button variant="danger" onClick={cut} disabled={action.busy}>
            Couper le lien
          </Button>
        )}
      </div>
      {question}
    </div>
  );
}
