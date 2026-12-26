"use client";

import Link from "next/link";
import { useState } from "react";

import { Alert, Button, buttonClass } from "@/components/ui";
import { api } from "@/lib/api";
import { smsHref, whatsappHref } from "@/lib/crm-execution";
import { formatDateTime } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import { clientMessage } from "@/lib/quote-page";
import type { ClientAnswer, CrmQuote } from "@/lib/types";

/** Signed by the client as it is now (ADR-093): changed only once taken back. */
export function signedByClient(quote: CrmQuote): boolean {
  return (
    quote.stage === "accepted" &&
    quote.client?.answer === "accepted" &&
    quote.client.this_version
  );
}

function Answer({ client, quote }: { client: ClientAnswer; quote: CrmQuote }) {
  const when = formatDateTime(client.answered_at);
  if (client.answer === "refused")
    return (
      <Alert tone="warning">
        Le client a refusé ce devis le {when}.
        {client.comment && (
          <span className="mt-1 block whitespace-pre-line">
            « {client.comment} »
          </span>
        )}
      </Alert>
    );
  if (client.answer !== "accepted") return null;
  const who = [
    client.signer_name,
    client.signer_role && `(${client.signer_role})`,
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <Alert tone={client.this_version ? "ok" : "info"}>
      {client.this_version
        ? `Accepté et signé en ligne par ${who} le ${when}.`
        : `${who} a signé une version précédente de ce devis le ${when}.`}
      <span className="mt-2 flex flex-wrap items-center gap-3">
        {client.signed_file_id ? (
          <Link
            href={`/fichier/${client.signed_file_id}`}
            className={buttonClass("secondary")}
          >
            Voir le devis signé
          </Link>
        ) : (
          "La copie signée se prépare."
        )}
        {client.signed_file_id && (
          <span>
            {client.copy_sent_to
              ? `Copie envoyée à ${client.copy_sent_to}.`
              : quote.sent_to
                ? "La copie du client n'est pas partie : envoyez-lui le fichier."
                : "Le client télécharge sa copie depuis son lien."}
          </span>
        )}
      </span>
    </Alert>
  );
}

/** What the client did from the link of the quote, and the link itself to send by SMS or
 * WhatsApp (the e-mail holds it already). */
export function QuoteClientPanel({
  quote,
  onChanged,
}: {
  quote: CrmQuote;
  onChanged: (quote?: CrmQuote) => void;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const action = useAction();
  const client = quote.client;
  const waiting = quote.stage === "sent";
  const linkable =
    quote.status === "ready" &&
    !quote.stale &&
    (quote.stage === "draft" || waiting);

  async function share() {
    const made = await action.run(() =>
      api<{ url: string }>(`/crm/quotes/${quote.id}/link`, { method: "POST" }),
    );
    if (!made) return;
    setUrl(made.url);
    setCopied(false);
    onChanged();
  }

  async function answered(id: string) {
    const next = await action.run(() =>
      api<CrmQuote>(`/crm/quotes/${quote.id}/questions/${id}/answered`, {
        method: "POST",
      }),
    );
    if (next) onChanged(next);
  }

  const message = url ? clientMessage(quote.number, url) : "";
  return (
    <div className="space-y-3">
      {client && <Answer client={client} quote={quote} />}
      {waiting && client?.link === "changed" && quote.status === "ready" && (
        <Alert tone="warning">
          Le devis a changé depuis son envoi : le client ne peut plus
          l&apos;accepter avec le lien qu&apos;il a reçu. Renvoyez-le.
        </Alert>
      )}
      {waiting && client?.link === "expired" && (
        <Alert tone="warning">
          Le devis n&apos;est plus valable : le client ne peut plus
          l&apos;accepter en ligne. Changez sa durée de validité, puis
          renvoyez-le.
        </Alert>
      )}
      {!!client?.questions.length && (
        <section className="rounded-lg bg-slate-50 p-3 text-sm">
          <h3 className="font-semibold text-slate-900">Questions du client</h3>
          <ul className="mt-2 space-y-3">
            {client.questions.map((q) => (
              <li key={q.id} className="space-y-1">
                <p className="whitespace-pre-line text-slate-900">{q.text}</p>
                <p className="text-xs text-slate-600">
                  {formatDateTime(q.asked_at)}
                  {q.reply_to && ` · Répondre à : ${q.reply_to}`}
                </p>
                {q.answered_at ? (
                  <p className="text-xs text-emerald-800">Répondu</p>
                ) : (
                  <Button
                    variant="secondary"
                    busy={action.busy}
                    onClick={() => answered(q.id)}
                  >
                    J&apos;ai répondu
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      {url && linkable ? (
        <div className="space-y-2 rounded-lg bg-slate-50 p-3 text-sm">
          <p className="text-slate-800">
            Avec ce lien, le client lit le devis, l&apos;accepte et le signe sur
            son téléphone, sans compte.
          </p>
          <p className="break-all rounded bg-white px-3 py-2 font-mono text-xs ring-1 ring-slate-300">
            {url}
          </p>
          <div className="flex flex-wrap gap-2">
            <a
              href={smsHref(null, message)}
              className={buttonClass("secondary")}
            >
              Envoyer par SMS
            </a>
            <a
              href={whatsappHref(message)}
              target="_blank"
              rel="noreferrer"
              className={buttonClass("secondary")}
            >
              Envoyer par WhatsApp
            </a>
            <Button
              variant="secondary"
              onClick={() =>
                navigator.clipboard
                  .writeText(url)
                  .then(() => setCopied(true))
                  .catch(() => setCopied(false))
              }
            >
              {copied ? "Copié" : "Copier le lien"}
            </Button>
          </div>
        </div>
      ) : (
        linkable && (
          <Button variant="ghost" busy={action.busy} onClick={share}>
            Envoyer par SMS ou WhatsApp
          </Button>
        )
      )}
      {action.error && <Alert tone="danger">{action.error}</Alert>}
    </div>
  );
}
