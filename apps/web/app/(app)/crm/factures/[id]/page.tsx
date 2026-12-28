"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { AssistantNote } from "@/components/crm/assistant-note";
import {
  CancelInvoiceDialog,
  ChorusWindow,
  ConfirmWindow,
  InvoiceStateBadge,
  PaymentWindow,
} from "@/components/crm/invoice-actions";
import { DeleteButton } from "@/components/delete-button";
import { InvoiceMailWindow } from "@/components/crm/mail-window";
import { InvoiceEditor } from "@/components/crm/invoice-editor";
import { Alert, Button, Card, Loading, PageTitle } from "@/components/ui";
import { api, apiDone } from "@/lib/api";
import { formatCents, formatDate, formatDateTime } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import {
  PAYMENT_METHOD_LABELS,
  QUOTE_PART_LABELS,
  invoiceActions,
  vatLabel,
} from "@/lib/invoices";
import type { BillingSettings, Invoice } from "@/lib/types";
import { useMadeFile } from "@/lib/use-made-file";

type Win = "issue" | "delete" | "send" | "remind" | "pay" | "chorus" | "cancel";

const SENT_HOW = {
  email: "Envoyée par e-mail",
  manual: "Marquée comme envoyée",
  chorus: "Déposée sur Chorus Pro",
} as const;

function Lines({ invoice }: { invoice: Invoice }) {
  return (
    <div>
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-slate-200 text-left text-xs text-slate-600">
            <th className="py-2 pr-3 font-semibold">Désignation</th>
            <th className="hidden @2xl/page:table-cell py-2 pr-3 text-right font-semibold">
              Quantité
            </th>
            <th className="hidden @2xl/page:table-cell py-2 pr-3 font-semibold">
              Unité
            </th>
            <th className="hidden @2xl/page:table-cell py-2 pr-3 text-right font-semibold">
              Prix HT
            </th>
            <th className="hidden @2xl/page:table-cell py-2 pr-3 text-right font-semibold">
              TVA
            </th>
            <th className="py-2 text-right font-semibold">Total HT</th>
          </tr>
        </thead>
        <tbody>
          {invoice.lines.map((l, i) => (
            <tr
              key={i}
              className={`border-b border-slate-100 ${l.flag === "no_price" ? "bg-amber-50" : ""}`}
            >
              <td className="py-2 pr-3">
                {l.label}
                {/* on a phone, the columns are said under the name */}
                <span className="block text-xs text-slate-600 @2xl/page:hidden">
                  {l.quantity.replace(".", ",")} {l.unit} ×{" "}
                  {formatCents(l.price_cents)} · TVA {vatLabel(l.vat_bp)}
                </span>
              </td>
              <td className="hidden @2xl/page:table-cell py-2 pr-3 text-right">
                {l.quantity.replace(".", ",")}
              </td>
              <td className="hidden @2xl/page:table-cell py-2 pr-3">
                {l.unit}
              </td>
              <td className="hidden @2xl/page:table-cell py-2 pr-3 text-right">
                {formatCents(l.price_cents)}
              </td>
              <td className="hidden @2xl/page:table-cell py-2 pr-3 text-right">
                {vatLabel(l.vat_bp)}
              </td>
              <td className="py-2 text-right align-top whitespace-nowrap">
                {formatCents(l.total_cents)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <dl className="ml-auto mt-3 grid max-w-sm grid-cols-[1fr_auto] gap-x-6 gap-y-1 text-sm">
        <dt className="text-slate-600">Total HT</dt>
        <dd className="text-right font-semibold">
          {formatCents(invoice.total_ht_cents)}
        </dd>
        {invoice.vat.map((v) => (
          <div key={v.vat_bp} className="contents">
            <dt className="text-slate-600">TVA {vatLabel(v.vat_bp)}</dt>
            <dd className="text-right">{formatCents(v.vat_cents)}</dd>
          </div>
        ))}
        <dt className="font-semibold text-slate-900">Total TTC</dt>
        <dd className="text-right font-bold">
          {formatCents(invoice.total_ttc_cents)}
        </dd>
      </dl>
    </div>
  );
}

/** Where the invoice comes from, and its credit note or the invoice it cancels. */
function Links({ invoice }: { invoice: Invoice }) {
  const links: { href: string; label: string }[] = [];
  if (invoice.credited_invoice_id)
    links.push({
      href: `/crm/factures/${invoice.credited_invoice_id}`,
      label: `Facture annulée${invoice.credited_number ? ` ${invoice.credited_number}` : ""}`,
    });
  if (invoice.credit_note_id)
    links.push({
      href: `/crm/factures/${invoice.credit_note_id}`,
      label: "Voir l'avoir",
    });
  if (invoice.contract_id)
    links.push({
      href: `/crm/contrats/${invoice.contract_id}`,
      label: "Le contrat",
    });
  if (invoice.quote_id)
    links.push({ href: `/crm/devis/${invoice.quote_id}`, label: "Le devis" });
  if (invoice.project_id)
    links.push({
      href: `/crm/chantiers/${invoice.project_id}`,
      label: "Le chantier",
    });
  links.push({
    href: `/crm/clients/${invoice.client_id}`,
    label: "Fiche du client",
  });
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1">
      {links.map((l) => (
        <Link
          key={l.href}
          href={l.href}
          className="text-sm font-semibold text-brand-navy underline"
        >
          {l.label}
        </Link>
      ))}
    </div>
  );
}

function InvoiceView() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const askedReminder = useSearchParams().get("relancer") === "1";
  const invoice = useApi<Invoice>(
    `/crm/invoices/${id}`,
    (i) => i.file_status === "making",
  );
  const settings = useApi<BillingSettings>("/crm/billing-settings");
  const [win, setWin] = useState<Win | null>(null);
  const [dismissed, setDismissed] = useState(false);
  const download = useMadeFile(`/crm/invoices/${id}/download`);
  const act = useAction();

  if (invoice.error && !invoice.data)
    return <Alert tone="danger">{invoice.error}</Alert>;
  const inv = invoice.data;
  if (!inv) return <Loading />;
  const actions = invoiceActions(inv);
  const has = (a: (typeof actions)[number]) => actions.includes(a);
  // « Relancer » from the dashboard opens the reminder at once (once)
  const open =
    win ?? (askedReminder && !dismissed && has("remind") ? "remind" : null);
  const close = () => {
    setWin(null);
    setDismissed(true);
  };
  const updated = (next: Invoice) => {
    invoice.setData(next);
    invoice.reload();
  };
  const credit = inv.kind === "credit";
  const draft = inv.state === "draft";
  const title = draft
    ? "Brouillon de facture"
    : `${credit ? "Avoir" : "Facture"} ${inv.number ?? ""}`;
  async function post(path: string, json?: unknown) {
    return act.run(() =>
      api<Invoice>(`/crm/invoices/${id}/${path}`, {
        method: "POST",
        json,
      }),
    );
  }
  async function copy() {
    const next = await post("copy");
    if (next) router.push(`/crm/factures/${next.id}`);
  }

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <p>
        <Link
          href="/crm/factures"
          className="text-sm text-brand-navy underline"
        >
          ← Toutes les factures
        </Link>
      </p>
      <PageTitle
        title={title}
        subtitle={[inv.client_name, inv.title].filter(Boolean).join(" — ")}
        icon="invoice"
        color="green"
        actions={<InvoiceStateBadge invoice={inv} />}
      />

      {inv.by_assistant && draft && <AssistantNote what="facture" />}

      <Card title={credit ? "L'avoir" : "La facture"} color="green">
        <div className="space-y-5">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm @2xl/page:grid-cols-4 @2xl/page:gap-x-8">
            <div>
              <dt className="text-slate-600">
                {draft ? "Créée le" : "Émise le"}
              </dt>
              <dd className="font-semibold">
                {formatDate(draft ? inv.created_at : inv.issued_on)}
              </dd>
            </div>
            {!credit && (
              <div>
                <dt className="text-slate-600">Échéance</dt>
                <dd
                  className={`font-semibold ${inv.late ? "text-red-700" : ""}`}
                >
                  {inv.due_on ? formatDate(inv.due_on) : "à l'émission"}
                </dd>
              </div>
            )}
            <div>
              <dt className="text-slate-600">Total TTC</dt>
              <dd className="font-semibold">
                {formatCents(inv.total_ttc_cents)}
              </dd>
            </div>
            {!credit && !draft && (
              <div>
                <dt className="text-slate-600">Reste à payer</dt>
                <dd
                  className={`text-lg font-bold ${inv.late ? "text-red-700" : "text-slate-900"}`}
                >
                  {formatCents(inv.remaining_cents)}
                </dd>
              </div>
            )}
            {inv.quote_part && (
              <div>
                <dt className="text-slate-600">Sur le devis</dt>
                <dd className="font-semibold">
                  {QUOTE_PART_LABELS[inv.quote_part]}
                </dd>
              </div>
            )}
            {inv.period_start && inv.period_end && (
              <div className="col-span-2 @2xl/page:col-span-1">
                <dt className="text-slate-600">Période</dt>
                <dd className="font-semibold">
                  du {formatDate(inv.period_start)} au{" "}
                  {formatDate(inv.period_end)}
                </dd>
              </div>
            )}
          </dl>
          {inv.sent_at && inv.sent_how && (
            <p className="text-sm text-slate-700">
              {SENT_HOW[inv.sent_how]} le {formatDateTime(inv.sent_at)}
              {inv.sent_to ? ` à ${inv.sent_to}` : ""}.
            </p>
          )}
          <Links invoice={inv} />

          {!draft && inv.file_status === "making" && (
            <Alert tone="info">Le fichier se prépare…</Alert>
          )}
          {!draft && inv.file_status === "error" && (
            <Alert tone="danger">
              {inv.file_error ?? "Le fichier n'a pas pu être fait."}
            </Alert>
          )}

          {draft ? (
            <div className="space-y-3">
              {inv.missing.length > 0 && (
                <div className="rounded-md bg-amber-50 p-4 ring-1 ring-inset ring-amber-300">
                  <p className="text-sm font-semibold text-amber-900">
                    À compléter avant d&apos;émettre
                  </p>
                  <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
                    {inv.missing.map((m) => (
                      <li key={m.key}>
                        <Link
                          href={m.href}
                          className="text-brand-navy underline"
                        >
                          {m.label}
                        </Link>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <div className="flex flex-wrap gap-2">
                <Button
                  disabled={inv.missing.length > 0}
                  onClick={() => setWin("issue")}
                >
                  Émettre la facture
                </Button>
                <Button variant="danger" onClick={() => setWin("delete")}>
                  Supprimer le brouillon
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap gap-2">
              {has("download") && (
                <>
                  <Button busy={download.busy} onClick={() => download.see()}>
                    Voir
                  </Button>
                  <Button
                    variant="secondary"
                    busy={download.busy}
                    onClick={() => download.save()}
                  >
                    Télécharger le PDF
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() => download.save({ format: "docx" })}
                  >
                    Télécharger le Word
                  </Button>
                </>
              )}
              {has("remake") && (
                <Button
                  busy={act.busy}
                  onClick={async () => {
                    const next = await post("file");
                    if (next) updated(next);
                  }}
                >
                  Refaire le fichier
                </Button>
              )}
              {has("send") && (
                <Button variant="secondary" onClick={() => setWin("send")}>
                  Envoyer par e-mail
                </Button>
              )}
              {has("mark_sent") && inv.client_kind === "public" && (
                <Button variant="secondary" onClick={() => setWin("chorus")}>
                  Déposer sur Chorus Pro
                </Button>
              )}
              {has("mark_sent") && (
                <Button
                  variant="ghost"
                  busy={act.busy}
                  onClick={async () => {
                    const next = await post("mark-sent", { how: "manual" });
                    if (next) updated(next);
                  }}
                >
                  Marquer comme envoyée
                </Button>
              )}
              {has("remind") && (
                <Button variant="secondary" onClick={() => setWin("remind")}>
                  Relancer
                </Button>
              )}
              {has("pay") && (
                <Button variant="secondary" onClick={() => setWin("pay")}>
                  Enregistrer un paiement
                </Button>
              )}
              {has("copy") && (
                <Button variant="secondary" busy={act.busy} onClick={copy}>
                  Copier en brouillon
                </Button>
              )}
              {has("cancel") && (
                <Button variant="danger" onClick={() => setWin("cancel")}>
                  Annuler par un avoir
                </Button>
              )}
            </div>
          )}
          {download.error && <Alert tone="danger">{download.error}</Alert>}
          {act.error && <Alert tone="danger">{act.error}</Alert>}
        </div>
      </Card>

      {draft ? (
        <Card title="Modifier le brouillon" color="green">
          <InvoiceEditor invoice={inv} onSaved={updated} />
        </Card>
      ) : (
        <Card title="Lignes" color="slate">
          <Lines invoice={inv} />
          {inv.note && (
            <p className="mt-4 whitespace-pre-line text-sm text-slate-700">
              {inv.note}
            </p>
          )}
        </Card>
      )}

      {!credit && !draft && (
        <Card title="Paiements et relances" color="slate">
          <div className="space-y-4 text-sm">
            {inv.payments.length === 0 ? (
              <p className="text-slate-600">Aucun paiement enregistré.</p>
            ) : (
              <ul className="divide-y divide-slate-100">
                {inv.payments.map((p) => (
                  <li
                    key={p.id}
                    className="flex flex-wrap items-center justify-between gap-2 py-2"
                  >
                    <span>
                      {formatDate(p.paid_on)} —{" "}
                      <strong>{formatCents(p.amount_cents)}</strong> (
                      {PAYMENT_METHOD_LABELS[p.method]})
                      {p.note ? ` · ${p.note}` : ""}
                    </span>
                    {inv.state !== "cancelled" && (
                      <DeleteButton
                        variant="ghost"
                        title="Supprimer ce paiement ?"
                        onConfirm={async () => {
                          await apiDone(
                            `/crm/invoices/${id}/payments/${p.id}`,
                            { method: "DELETE" },
                          );
                          invoice.reload();
                        }}
                      >
                        <p>
                          {formatCents(p.amount_cents)}, le{" "}
                          {formatDate(p.paid_on)}. La facture redevient à
                          encaisser pour ce montant.
                        </p>
                      </DeleteButton>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {inv.reminders.length > 0 && (
              <ul className="space-y-1 text-slate-700">
                {inv.reminders.map((r) => (
                  <li key={r.id}>
                    Relance {r.level} envoyée le {formatDateTime(r.sent_at)} à{" "}
                    {r.sent_to}
                  </li>
                ))}
              </ul>
            )}
            {inv.reminder_due != null && has("remind") && (
              <p className="font-semibold text-red-700">
                Relance {inv.reminder_due} conseillée.
              </p>
            )}
          </div>
        </Card>
      )}

      {open === "issue" && (
        <ConfirmWindow
          id="invoice-issue"
          title="Émettre la facture"
          confirmLabel="Émettre la facture"
          onConfirm={async () =>
            updated(
              await api<Invoice>(`/crm/invoices/${id}/issue`, {
                method: "POST",
              }),
            )
          }
          onClose={close}
        >
          <p>Une fois émise, la facture ne se modifie plus.</p>
          {settings.data && (
            <p>
              Elle prendra le numéro{" "}
              <strong>{settings.data.next_number}</strong>. Enregistrez
              d&apos;abord vos derniers changements.
            </p>
          )}
        </ConfirmWindow>
      )}
      {open === "delete" && (
        <ConfirmWindow
          id="invoice-delete"
          title="Supprimer le brouillon"
          confirmLabel="Supprimer le brouillon"
          danger
          onConfirm={async () => {
            await apiDone(`/crm/invoices/${id}`, { method: "DELETE" });
            router.replace("/crm/factures");
          }}
          onClose={close}
        >
          <p>Le brouillon est supprimé. Une facture émise, elle, reste.</p>
        </ConfirmWindow>
      )}
      {open === "cancel" && (
        <CancelInvoiceDialog
          invoice={inv}
          onDone={invoice.reload}
          onClose={close}
        />
      )}
      {(open === "send" || open === "remind") && (
        <InvoiceMailWindow
          invoice={inv}
          purpose={open === "send" ? "send" : "reminder"}
          onDone={updated}
          onClose={close}
        />
      )}
      {open === "pay" && (
        <PaymentWindow invoice={inv} onDone={updated} onClose={close} />
      )}
      {open === "chorus" && (
        <ChorusWindow invoice={inv} onDone={updated} onClose={close} />
      )}
    </div>
  );
}

export default function InvoicePage() {
  return (
    <Suspense fallback={<Loading />}>
      <InvoiceView />
    </Suspense>
  );
}
