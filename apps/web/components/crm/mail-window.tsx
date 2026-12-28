"use client";

import { type FormEvent, useState } from "react";

import { Modal } from "@/components/crm/invoice-actions";
import { Alert, Button, Field, Input, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type {
  CrmOrder,
  CrmQuote,
  Invoice,
  InvoiceEmail as MailDraft,
} from "@/lib/types";

/**
 * « Envoyer par e-mail »: the e-mail Pilao proposes, read and changed by the user, sent only on
 * their click. The PDF goes with it, a copy to the user.
 */
function MailWindow<T>({
  id,
  title = () => "Envoyer par e-mail",
  draft: path,
  send: target,
  joined = "Le PDF est joint. Vous recevez une copie.",
  sendLabel = "Envoyer",
  onDone,
  onClose,
}: {
  id: string;
  title?: (draft: MailDraft | undefined) => string;
  /** Where the e-mail proposed is read, and where it is sent. */
  draft: string;
  send: string;
  joined?: string;
  sendLabel?: string;
  onDone: (next: T) => void;
  onClose: () => void;
}) {
  const draft = useApi<MailDraft>(path);
  const [to, setTo] = useState<string | null>(null);
  const [subject, setSubject] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const send = useAction();
  const d = draft.data;
  const toValue = to ?? d?.to ?? "";
  const subjectValue = subject ?? d?.subject ?? "";
  const messageValue = message ?? d?.message ?? "";

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const json = {
      to: toValue.trim(),
      subject: subjectValue.trim(),
      message: messageValue.trim(),
    };
    const next = await send.run(() => api<T>(target, { json }));
    if (next) {
      onDone(next);
      onClose();
    }
  }

  return (
    <Modal id={id} title={title(d)} onClose={onClose}>
      {draft.error && <Alert tone="danger">{draft.error}</Alert>}
      {!d ? (
        !draft.error && (
          <p className="text-sm text-slate-600">
            Préparation de l&apos;e-mail…
          </p>
        )
      ) : (
        <form onSubmit={onSubmit} noValidate className="space-y-4">
          <p className="text-sm text-slate-700">
            De : <span className="break-words">{d.sender}</span>
          </p>
          <Field label="À" htmlFor={`${id}-to`}>
            <Input
              id={`${id}-to`}
              type="email"
              list={`${id}-recipients`}
              value={toValue}
              onChange={(e) => setTo(e.target.value)}
            />
          </Field>
          <datalist id={`${id}-recipients`}>
            {d.recipients.map((r) => (
              <option key={r.email} value={r.email}>
                {r.name}
              </option>
            ))}
          </datalist>
          {d.recipients.length > 1 && (
            <div className="flex flex-wrap gap-2 text-xs">
              {d.recipients.map((r) => (
                <button
                  key={r.email}
                  type="button"
                  className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-800 ring-1 ring-inset ring-slate-300 hover:bg-slate-200"
                  onClick={() => setTo(r.email)}
                >
                  {r.name ? `${r.name} — ${r.email}` : r.email}
                </button>
              ))}
            </div>
          )}
          <Field label="Objet" htmlFor={`${id}-subject`}>
            <Input
              id={`${id}-subject`}
              value={subjectValue}
              maxLength={200}
              onChange={(e) => setSubject(e.target.value)}
            />
          </Field>
          <Field label="Message" htmlFor={`${id}-message`}>
            <Textarea
              id={`${id}-message`}
              rows={9}
              maxLength={5000}
              value={messageValue}
              onChange={(e) => setMessage(e.target.value)}
            />
          </Field>
          <p className="text-xs text-slate-600">{joined}</p>
          {send.error && <Alert tone="danger">{send.error}</Alert>}
          <div className="flex flex-wrap justify-end gap-2">
            <Button type="button" variant="ghost" onClick={onClose}>
              Retour
            </Button>
            <Button
              type="submit"
              busy={send.busy}
              disabled={!toValue.trim() || !subjectValue.trim()}
            >
              {sendLabel}
            </Button>
          </div>
        </form>
      )}
    </Modal>
  );
}

type Window<T> = { onDone: (next: T) => void; onClose: () => void };

export function InvoiceMailWindow({
  invoice,
  purpose,
  ...window
}: Window<Invoice> & {
  invoice: Pick<Invoice, "id">;
  purpose: "send" | "reminder";
}) {
  const root = `/crm/invoices/${invoice.id}`;
  const reminder = purpose === "reminder";
  return (
    <MailWindow<Invoice>
      id={`invoice-mail-${purpose}`}
      title={(d) =>
        reminder
          ? `Relancer${d?.level ? ` (relance ${d.level})` : ""}`
          : "Envoyer par e-mail"
      }
      draft={`${root}/email?purpose=${purpose}`}
      send={`${root}/${reminder ? "reminders" : "send"}`}
      sendLabel={reminder ? "Envoyer la relance" : "Envoyer"}
      {...window}
    />
  );
}

export function OrderMailWindow({
  order,
  ...window
}: Window<CrmOrder> & { order: CrmOrder }) {
  return (
    <MailWindow<CrmOrder>
      id="order-mail"
      draft={`/crm/orders/${order.id}/email`}
      send={`/crm/orders/${order.id}/send`}
      joined="Le bon de commande (PDF) est joint. Vous recevez une copie."
      {...window}
    />
  );
}

export function QuoteMailWindow({
  quote,
  ...window
}: Window<CrmQuote> & { quote: CrmQuote }) {
  return (
    <MailWindow<CrmQuote>
      id="quote-mail"
      draft={`/crm/quotes/${quote.id}/email`}
      send={`/crm/quotes/${quote.id}/send`}
      joined="Le devis (PDF) est joint. À la place de [lien du devis], le client reçoit le lien où il accepte et signe le devis. Vous recevez une copie."
      {...window}
    />
  );
}
