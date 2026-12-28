"use client";

import { useState } from "react";

import {
  CancelInvoiceDialog,
  PaymentWindow,
} from "@/components/crm/invoice-actions";
import { InvoiceMailWindow } from "@/components/crm/mail-window";
import { type MenuProps, useMenu } from "@/components/crm/menu-tools";
import { ConfirmDialog } from "@/components/dialog";
import { type MenuItem, RowMenu } from "@/components/row-menu";
import { api, apiDone } from "@/lib/api";
import { type InvoiceAction, invoiceActions } from "@/lib/invoices";
import type { InvoiceItem } from "@/lib/types";

type Window = "delete" | "send" | "mark_sent" | "remind" | "pay" | "cancel";

/** « ⋯ » of an invoice (ADR-103): a draft is read again on its page before it is issued; an
 * issued invoice is never changed nor deleted, a credit note cancels it. */
export function InvoiceMenu({
  invoice,
  ...props
}: { invoice: InvoiceItem } & MenuProps) {
  const { onChanged, onNotice } = props;
  const [win, setWin] = useState<Window | null>(null);
  const { now, make, see, go } = useMenu(props);
  const root = `/crm/invoices/${invoice.id}`;
  const what = invoice.kind === "credit" ? "L'avoir" : "La facture";
  const name = `${what} ${invoice.number ?? ""}`.trim();
  const close = () => setWin(null);
  const done = (text: string) => {
    onChanged();
    onNotice({ text });
  };

  const items: Partial<Record<InvoiceAction, MenuItem>> = {
    edit: {
      label: "Relire et émettre",
      icon: "compose",
      onSelect: () => go(`/crm/factures/${invoice.id}`),
    },
    delete: {
      label: "Supprimer",
      icon: "trash",
      danger: true,
      onSelect: () => setWin("delete"),
    },
    download: {
      label: "Voir le PDF",
      icon: "documents",
      onSelect: () => see(`${root}/download`),
    },
    remake: {
      label: "Refaire le fichier",
      icon: "rotate",
      onSelect: () =>
        now(
          () => api(`${root}/file`, { method: "POST" }),
          `Le fichier se prépare.`,
        ),
    },
    send: {
      label: "Envoyer par e-mail",
      icon: "send",
      onSelect: () => setWin("send"),
    },
    mark_sent: {
      label: "Marquer comme envoyée",
      icon: "external",
      onSelect: () => setWin("mark_sent"),
    },
    remind: {
      label: "Relancer le client",
      icon: "bell",
      onSelect: () => setWin("remind"),
    },
    pay: {
      label: "Enregistrer un paiement",
      icon: "check",
      onSelect: () => setWin("pay"),
    },
    copy: {
      label: "Copier en brouillon",
      icon: "copy",
      onSelect: () => make(`${root}/copy`, "/crm/factures"),
    },
    cancel: {
      label: "Annuler par un avoir",
      icon: "close",
      danger: true,
      onSelect: () => setWin("cancel"),
    },
  };

  return (
    <>
      <RowMenu
        label={`Actions sur ${invoice.number ?? `le brouillon « ${invoice.title} »`}`}
        items={invoiceActions(invoice).flatMap((a) => items[a] ?? [])}
      />
      {win === "delete" && (
        <ConfirmDialog
          title="Supprimer ce brouillon de facture ?"
          confirmLabel="Supprimer le brouillon"
          onConfirm={async () => {
            await apiDone(root, { method: "DELETE" });
            done("Le brouillon de facture est supprimé.");
          }}
          onClose={close}
        >
          <p>
            <strong>{invoice.title}</strong>, {invoice.client_name}
          </p>
          <p>Il n&apos;a pas de numéro : vos factures émises restent.</p>
        </ConfirmDialog>
      )}
      {(win === "send" || win === "remind") && (
        <InvoiceMailWindow
          invoice={invoice}
          purpose={win === "send" ? "send" : "reminder"}
          onDone={() =>
            done(
              win === "send"
                ? `${name} est ${invoice.kind === "credit" ? "envoyé" : "envoyée"}.`
                : "La relance est envoyée.",
            )
          }
          onClose={close}
        />
      )}
      {win === "mark_sent" && (
        <ConfirmDialog
          title={`${name} est déjà partie autrement ?`}
          confirmLabel="Marquer comme envoyée"
          danger={false}
          onConfirm={async () => {
            await api(`${root}/mark-sent`, { json: { how: "manual" } });
            done(`${name} est marquée comme envoyée.`);
          }}
          onClose={close}
        >
          <p>
            Par courrier, en main propre… Pilao le note, sans rien envoyer. Pour
            un client public, « Déposer sur Chorus Pro » est sur la page de la
            facture.
          </p>
        </ConfirmDialog>
      )}
      {win === "pay" && (
        <PaymentWindow
          invoice={invoice}
          onDone={(next) =>
            done(
              next.state === "paid"
                ? `${name} est payée.`
                : "Le paiement est enregistré.",
            )
          }
          onClose={close}
        />
      )}
      {win === "cancel" && (
        <CancelInvoiceDialog
          invoice={invoice}
          onDone={() => done(`${name} est annulée par un avoir.`)}
          onClose={close}
        />
      )}
    </>
  );
}
