"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { QuoteMailWindow } from "@/components/crm/mail-window";
import {
  QuoteClientPanel,
  signedByClient,
} from "@/components/crm/quote-client";
import { Alert, Badge, Button, Field, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { LOST_REASONS, QUOTE_FLAG_LABELS, STAGE_LABELS } from "@/lib/crm";
import { formatDate } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import type {
  CrmClientItem,
  CrmQuote,
  LostReason,
  QuoteStage,
} from "@/lib/types";

const STAGE_TONE = {
  draft: "neutral",
  sent: "info",
  accepted: "ok",
  lost: "danger",
} as const;

export function StageBadge({ stage }: { stage: QuoteStage }) {
  return <Badge tone={STAGE_TONE[stage]}>{STAGE_LABELS[stage]}</Badge>;
}

export function FlagBadges({ quote }: { quote: CrmQuote }) {
  return (
    <>
      {quote.flags.map((f) => (
        <Badge key={f} tone={f === "follow_up" ? "warning" : "danger"}>
          {QUOTE_FLAG_LABELS[f]}
        </Badge>
      ))}
    </>
  );
}

/**
 * Where the quote is: « Envoyer par e-mail » or « Marquer comme envoyé », « Accepté », « Perdu » (with its reason),
 * then « Créer le contrat » once accepted. A consultation's quote moves here too.
 */
export function QuoteStagePanel({
  quote,
  onChanged,
}: {
  quote: CrmQuote;
  onChanged: (quote: CrmQuote) => void;
}) {
  const router = useRouter();
  const [losing, setLosing] = useState(false);
  const [copying, setCopying] = useState(false);
  const [mailing, setMailing] = useState(false);
  const [copyTo, setCopyTo] = useState(quote.client_id ?? "");
  const clients = useApi<CrmClientItem[]>(copying ? "/crm/clients" : null);
  const [reason, setReason] = useState<LostReason | "">("");
  const action = useAction();

  async function move(stage: QuoteStage, lost_reason?: LostReason) {
    const next = await action.run(() =>
      api<CrmQuote>(`/crm/quotes/${quote.id}/stage`, {
        method: "PUT",
        json: { stage, lost_reason: lost_reason ?? null },
      }),
    );
    if (next) {
      setLosing(false);
      setReason("");
      onChanged(next);
    }
  }

  async function makeContract() {
    const contract = await action.run(() =>
      api<{ id: string }>(`/crm/quotes/${quote.id}/contract`, {
        method: "POST",
      }),
    );
    if (contract) router.push(`/crm/contrats/${contract.id}`);
  }

  async function planProject() {
    const project = await action.run(() =>
      api<{ id: string }>(`/crm/quotes/${quote.id}/project`, {
        method: "POST",
      }),
    );
    if (project) router.push(`/crm/chantiers/${project.id}`);
  }

  async function copy() {
    const next = await action.run(() =>
      api<CrmQuote>(`/crm/quotes/${quote.id}/copy`, {
        json: { client_id: copyTo || null },
      }),
    );
    if (next) router.push(`/crm/devis/${next.id}`);
  }

  const ready = quote.status === "ready";
  const lostLabel = LOST_REASONS.find((r) => r.id === quote.lost_reason);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-sm text-slate-800">
        <span>Étape :</span>
        <StageBadge stage={quote.stage} />
        <FlagBadges quote={quote} />
        {quote.sent_at && (
          <span>
            Envoyé le {formatDate(quote.sent_at)}
            {quote.sent_to ? ` à ${quote.sent_to}` : ""}
          </span>
        )}
        {quote.decided_at && quote.stage !== "sent" && (
          <span>
            · {quote.stage === "accepted" ? "Accepté" : "Perdu"} le{" "}
            {formatDate(quote.decided_at)}
            {lostLabel && ` (${lostLabel.label.toLowerCase()})`}
          </span>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        {(quote.stage === "draft" || quote.stage === "sent") && (
          <Button
            variant={quote.stage === "draft" ? "primary" : "secondary"}
            disabled={!ready || !quote.has_pdf}
            title={ready ? undefined : "Le document se prépare."}
            onClick={() => setMailing(true)}
          >
            {quote.stage === "draft"
              ? "Envoyer par e-mail"
              : "Renvoyer par e-mail"}
          </Button>
        )}
        {quote.stage === "draft" && (
          <Button
            variant="secondary"
            busy={action.busy}
            disabled={!ready}
            title={ready ? undefined : "Le document se prépare."}
            onClick={() => move("sent")}
          >
            Marquer comme envoyé
          </Button>
        )}
        {(quote.stage === "draft" || quote.stage === "sent") && (
          <>
            <Button
              variant="secondary"
              busy={action.busy}
              onClick={() => move("accepted")}
            >
              Accepté
            </Button>
            <Button
              variant="secondary"
              aria-expanded={losing}
              onClick={() => setLosing(!losing)}
            >
              Perdu
            </Button>
          </>
        )}
        {quote.stage === "accepted" &&
          (quote.contract_id ? (
            <Link
              href={`/crm/contrats/${quote.contract_id}`}
              className="rounded-lg bg-brand-navy px-4 py-2 text-sm font-semibold text-white hover:opacity-90"
            >
              Voir le contrat
            </Link>
          ) : (
            <Button busy={action.busy} onClick={makeContract}>
              Créer le contrat
            </Button>
          ))}
        {quote.stage === "accepted" && (
          <Button variant="secondary" busy={action.busy} onClick={planProject}>
            Planifier le chantier
          </Button>
        )}
        {quote.stage !== "draft" && (
          <Button
            variant="ghost"
            busy={action.busy}
            onClick={() => {
              if (
                !signedByClient(quote) ||
                window.confirm(
                  "Le client a signé ce devis. Le remettre en brouillon ? Il devra le signer de nouveau ; la copie signée est gardée.",
                )
              )
                void move("draft");
            }}
          >
            Remettre en brouillon
          </Button>
        )}
      </div>
      <QuoteClientPanel
        quote={quote}
        onChanged={(next) => onChanged(next ?? quote)}
      />
      {!quote.bid_id && (
        <div>
          <Button
            variant="ghost"
            aria-expanded={copying}
            onClick={() => setCopying(!copying)}
          >
            Copier le devis
          </Button>
          {copying && (
            <div className="mt-2 flex flex-wrap items-end gap-2 rounded-lg bg-slate-50 p-3">
              <Field label="Pour le client" htmlFor="copy-client">
                <Select
                  id="copy-client"
                  value={copyTo}
                  onChange={(e) => setCopyTo(e.target.value)}
                >
                  {quote.client_id &&
                    !clients.data?.some((c) => c.id === quote.client_id) && (
                      <option value={quote.client_id}>
                        {quote.client_name ?? "Le même client"}
                      </option>
                    )}
                  {clients.data?.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Button busy={action.busy} disabled={!copyTo} onClick={copy}>
                Faire une copie en brouillon
              </Button>
            </div>
          )}
        </div>
      )}
      {losing && (
        <div className="flex flex-wrap items-end gap-2 rounded-lg bg-slate-50 p-3">
          <Field label="Pourquoi est-il perdu ?" htmlFor="lost-reason">
            <Select
              id="lost-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value as LostReason)}
            >
              <option value="">Choisir…</option>
              {LOST_REASONS.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.label}
                </option>
              ))}
            </Select>
          </Field>
          <Button
            variant="danger"
            busy={action.busy}
            disabled={!reason}
            onClick={() => reason && move("lost", reason)}
          >
            Marquer comme perdu
          </Button>
        </div>
      )}
      {action.error && <Alert tone="danger">{action.error}</Alert>}
      {mailing && (
        <QuoteMailWindow
          quote={quote}
          onDone={onChanged}
          onClose={() => setMailing(false)}
        />
      )}
    </div>
  );
}
