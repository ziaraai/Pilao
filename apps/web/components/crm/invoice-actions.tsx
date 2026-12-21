"use client";

import {
  type FormEvent,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react";

import {
  Alert,
  Badge,
  Button,
  Field,
  Input,
  Select,
  Textarea,
} from "@/components/ui";
import { api } from "@/lib/api";
import { parisToday } from "@/lib/crm-execution";
import { centsToInput, formatCents, parseEuros } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import {
  INVOICE_STATE_LABELS,
  LATE_LABEL,
  PAYMENT_METHOD_LABELS,
} from "@/lib/invoices";
import type { Tone } from "@/lib/labels";
import type {
  Invoice,
  InvoiceEmail,
  InvoiceItem,
  InvoiceState,
  PaymentMethod,
} from "@/lib/types";

const STATE_TONE: Record<InvoiceState, Tone> = {
  draft: "neutral",
  issued: "info",
  sent: "info",
  partly_paid: "warning",
  paid: "ok",
  cancelled: "neutral",
};

export function InvoiceStateBadge({
  invoice,
}: {
  invoice: Pick<InvoiceItem, "state" | "late" | "kind">;
}) {
  if (invoice.late) return <Badge tone="danger">{LATE_LABEL}</Badge>;
  if (invoice.kind === "credit" && invoice.state !== "draft")
    return <Badge tone="neutral">Avoir</Badge>;
  return (
    <Badge tone={STATE_TONE[invoice.state]}>
      {INVOICE_STATE_LABELS[invoice.state]}
    </Badge>
  );
}

/** A native modal window: the focus stays inside, Échap closes it. */
export function Modal({
  id,
  title,
  onClose,
  children,
}: {
  id: string;
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={`${id}-title`}
      onClose={onClose}
      className="w-[min(40rem,calc(100vw-2rem))] rounded-lg p-0 shadow-xl backdrop:bg-slate-900/50"
    >
      <div className="space-y-4 p-5">
        <h2 id={`${id}-title`} className="text-lg font-bold text-brand-navy">
          {title}
        </h2>
        {children}
      </div>
    </dialog>
  );
}

/** A window that asks before doing: « Émettre la facture », « Annuler par un avoir »… */
export function ConfirmWindow({
  id,
  title,
  children,
  confirmLabel,
  danger = false,
  disabled = false,
  onConfirm,
  onClose,
}: {
  id: string;
  title: string;
  children: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  disabled?: boolean;
  onConfirm: () => Promise<unknown>;
  onClose: () => void;
}) {
  const action = useAction();
  async function confirm() {
    const done = await action.run(async () => {
      await onConfirm();
      return true;
    });
    if (done) onClose();
  }
  return (
    <Modal id={id} title={title} onClose={onClose}>
      <div className="space-y-2 text-sm text-slate-800">{children}</div>
      {action.error && <Alert tone="danger">{action.error}</Alert>}
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onClose}>
          Retour
        </Button>
        <Button
          type="button"
          variant={danger ? "danger" : "primary"}
          busy={action.busy}
          disabled={disabled}
          onClick={confirm}
        >
          {confirmLabel}
        </Button>
      </div>
    </Modal>
  );
}

/**
 * « Envoyer par e-mail » or « Relancer »: the e-mail Pilao proposes, read and changed by the
 * user, sent only on their click. The PDF goes with it, a copy to the user.
 */
export function MailWindow({
  invoice,
  purpose,
  onDone,
  onClose,
}: {
  invoice: Invoice;
  purpose: "send" | "reminder";
  onDone: (invoice: Invoice) => void;
  onClose: () => void;
}) {
  const draft = useApi<InvoiceEmail>(
    `/crm/invoices/${invoice.id}/email?purpose=${purpose}`,
  );
  const [to, setTo] = useState<string | null>(null);
  const [subject, setSubject] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const send = useAction();
  const d = draft.data;
  const toValue = to ?? d?.to ?? "";
  const subjectValue = subject ?? d?.subject ?? "";
  const messageValue = message ?? d?.message ?? "";
  const reminder = purpose === "reminder";

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const json = {
      to: toValue.trim(),
      subject: subjectValue.trim(),
      message: messageValue.trim(),
    };
    const next = await send.run(() =>
      api<Invoice>(
        `/crm/invoices/${invoice.id}/${reminder ? "reminders" : "send"}`,
        { json },
      ),
    );
    if (next) {
      onDone(next);
      onClose();
    }
  }

  const title = reminder
    ? `Relancer${d?.level ? ` (relance ${d.level})` : ""}`
    : "Envoyer par e-mail";
  return (
    <Modal id={`invoice-mail-${purpose}`} title={title} onClose={onClose}>
      {draft.error && <Alert tone="danger">{draft.error}</Alert>}
      {!d ? (
        <p className="text-sm text-slate-600">Préparation de l&apos;e-mail…</p>
      ) : (
        <form onSubmit={onSubmit} noValidate className="space-y-4">
          <Field label="À" htmlFor="invoice-mail-to">
            <Input
              id="invoice-mail-to"
              type="email"
              list="invoice-mail-recipients"
              value={toValue}
              onChange={(e) => setTo(e.target.value)}
            />
          </Field>
          <datalist id="invoice-mail-recipients">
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
          <Field label="Objet" htmlFor="invoice-mail-subject">
            <Input
              id="invoice-mail-subject"
              value={subjectValue}
              maxLength={200}
              onChange={(e) => setSubject(e.target.value)}
            />
          </Field>
          <Field label="Message" htmlFor="invoice-mail-message">
            <Textarea
              id="invoice-mail-message"
              rows={9}
              maxLength={5000}
              value={messageValue}
              onChange={(e) => setMessage(e.target.value)}
            />
          </Field>
          <p className="text-xs text-slate-600">
            Le PDF est joint. Vous recevez une copie.
          </p>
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
              {reminder ? "Envoyer la relance" : "Envoyer"}
            </Button>
          </div>
        </form>
      )}
    </Modal>
  );
}

/** « Enregistrer un paiement »: the date (today), the amount (what remains), the way, a note. */
export function PaymentWindow({
  invoice,
  onDone,
  onClose,
}: {
  invoice: Invoice;
  onDone: (invoice: Invoice) => void;
  onClose: () => void;
}) {
  const [day, setDay] = useState(parisToday());
  const [amount, setAmount] = useState(centsToInput(invoice.remaining_cents));
  const [method, setMethod] = useState<PaymentMethod>("transfer");
  const [note, setNote] = useState("");
  const [bad, setBad] = useState<string | null>(null);
  const save = useAction();

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const cents = parseEuros(amount);
    if (!day) return setBad("Choisissez la date du paiement.");
    if (cents == null || cents <= 0)
      return setBad("Écrivez le montant reçu (ex. 1 250,00).");
    if (cents > invoice.remaining_cents)
      return setBad(
        `Le paiement dépasse le reste à payer (${formatCents(invoice.remaining_cents)}).`,
      );
    setBad(null);
    const next = await save.run(() =>
      api<Invoice>(`/crm/invoices/${invoice.id}/payments`, {
        json: {
          paid_on: day,
          amount_cents: cents,
          method,
          note: note.trim() || null,
        },
      }),
    );
    if (next) {
      onDone(next);
      onClose();
    }
  }

  return (
    <Modal
      id="invoice-payment"
      title="Enregistrer un paiement"
      onClose={onClose}
    >
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Date" htmlFor="payment-day">
            <Input
              id="payment-day"
              type="date"
              max={parisToday()}
              value={day}
              onChange={(e) => setDay(e.target.value)}
            />
          </Field>
          <Field label="Montant reçu (€ TTC)" htmlFor="payment-amount">
            <Input
              id="payment-amount"
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          </Field>
          <Field label="Moyen" htmlFor="payment-method">
            <Select
              id="payment-method"
              value={method}
              onChange={(e) => setMethod(e.target.value as PaymentMethod)}
            >
              {Object.entries(PAYMENT_METHOD_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Field label="Note (facultatif)" htmlFor="payment-note">
          <Input
            id="payment-note"
            value={note}
            maxLength={500}
            placeholder="ex. chèque n° 1234567"
            onChange={(e) => setNote(e.target.value)}
          />
        </Field>
        {bad && <p className="text-sm text-red-700">{bad}</p>}
        {save.error && <Alert tone="danger">{save.error}</Alert>}
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Retour
          </Button>
          <Button type="submit" busy={save.busy}>
            Enregistrer le paiement
          </Button>
        </div>
      </form>
    </Modal>
  );
}

/** A public buyer: the invoice is put on Chorus Pro by the user, then marked as such. */
export function ChorusWindow({
  invoice,
  onDone,
  onClose,
}: {
  invoice: Invoice;
  onDone: (invoice: Invoice) => void;
  onClose: () => void;
}) {
  return (
    <ConfirmWindow
      id="invoice-chorus"
      title="Déposer sur Chorus Pro"
      confirmLabel="C'est fait : marquer comme déposée"
      onConfirm={async () =>
        onDone(
          await api<Invoice>(`/crm/invoices/${invoice.id}/mark-sent`, {
            json: { how: "chorus" },
          }),
        )
      }
      onClose={onClose}
    >
      <ol className="list-decimal space-y-1 pl-5">
        <li>Téléchargez la facture (PDF Factur-X).</li>
        <li>
          Ouvrez Chorus Pro (chorus-pro.gouv.fr), Factures émises, Déposer une
          facture.
        </li>
        <li>
          Déposez le fichier, vérifiez le n° d&apos;engagement
          {invoice.engagement_number
            ? ` (${invoice.engagement_number})`
            : ""}{" "}
          et le code service
          {invoice.service_code ? ` (${invoice.service_code})` : ""}, envoyez.
        </li>
      </ol>
    </ConfirmWindow>
  );
}
