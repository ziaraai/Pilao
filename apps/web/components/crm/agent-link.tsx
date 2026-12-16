"use client";

import { useState } from "react";

import { Alert, Button } from "@/components/ui";
import { api, apiDone } from "@/lib/api";
import { linkMessage, smsHref, whatsappHref } from "@/lib/crm-execution";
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
  const [copied, setCopied] = useState(false);
  const action = useAction();
  const firstName = agent.name.split(" ")[0] || agent.name;
  const message = url ? linkMessage(firstName, url) : "";

  async function make() {
    if (
      agent.has_link &&
      !url &&
      !window.confirm("Faire un nouveau lien ? L'ancien lien ne marchera plus.")
    )
      return;
    const res = await action.run(() =>
      api<{ url: string }>(`/crm/agents/${agent.id}/link`, { method: "POST" }),
    );
    if (res) {
      setUrl(res.url);
      setCopied(false);
      onChange();
    }
  }

  async function cut() {
    if (
      !window.confirm(
        `Couper le lien de ${agent.name} ? Sa page ne s'ouvrira plus.`,
      )
    )
      return;
    const ok = await action.run(() =>
      apiDone(`/crm/agents/${agent.id}/link`, { method: "DELETE" }),
    );
    if (ok !== undefined) {
      setUrl(null);
      onChange();
    }
  }

  async function copy() {
    if (!url) return;
    await navigator.clipboard
      .writeText(url)
      .then(() => setCopied(true))
      .catch(() => setCopied(false));
  }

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
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={copy}>
              {copied ? "Copié" : "Copier"}
            </Button>
            <a
              href={smsHref(agent.phone, message)}
              className="inline-flex items-center rounded-md px-3.5 py-2 text-sm font-semibold text-brand-navy ring-1 ring-inset ring-slate-400 hover:bg-white"
            >
              Envoyer par SMS
            </a>
            <a
              href={whatsappHref(message)}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center rounded-md px-3.5 py-2 text-sm font-semibold text-brand-navy ring-1 ring-inset ring-slate-400 hover:bg-white"
            >
              Envoyer par WhatsApp
            </a>
          </div>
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
        <Button onClick={make} busy={action.busy}>
          {agent.has_link || url ? "Nouveau lien" : "Créer le lien"}
        </Button>
        {(agent.has_link || url) && (
          <Button variant="danger" onClick={cut} disabled={action.busy}>
            Couper le lien
          </Button>
        )}
      </div>
    </div>
  );
}
