"use client";

import { useState } from "react";

import { OrderMailWindow } from "@/components/crm/mail-window";
import { type MenuProps, useMenu } from "@/components/crm/menu-tools";
import { ReceiveWindow } from "@/components/crm/order-actions";
import { ConfirmDialog } from "@/components/dialog";
import { type MenuItem, RowMenu } from "@/components/row-menu";
import { api, apiDone } from "@/lib/api";
import { type OrderAction, orderActions } from "@/lib/logistics";
import type { CrmOrder } from "@/lib/types";

type Window = "send" | "other" | "receive" | "close" | "cancel" | "delete";

/** « ⋯ » of an order to a supplier (ADR-103): a draft is read again on its page before it is
 * placed; what was received is written down from here. */
export function OrderMenu({
  order: o,
  ...props
}: { order: CrmOrder } & MenuProps) {
  const [win, setWin] = useState<Window | null>(null);
  const { see, go } = useMenu(props);
  const root = `/crm/orders/${o.id}`;
  const name = o.number ? `La commande ${o.number}` : "Le brouillon";
  const close = () => setWin(null);
  const done = (text: string) => {
    props.onChanged();
    props.onNotice({ text });
  };
  const post = async (step: string, text: string) => {
    await api(`${root}/${step}`, { method: "POST" });
    done(text);
  };

  const items: Record<OrderAction, MenuItem> = {
    edit: {
      label: "Relire et passer",
      icon: "compose",
      onSelect: () => go(`/crm/commandes/${o.id}`),
    },
    see: {
      label: "Voir le bon (PDF)",
      icon: "documents",
      onSelect: () => see(`${root}/download`),
    },
    send: {
      label: "Envoyer par e-mail",
      icon: "send",
      onSelect: () => setWin("send"),
    },
    other: {
      label: "Commandée autrement",
      icon: "external",
      onSelect: () => setWin("other"),
    },
    receive: {
      label: "Noter ce qui est reçu",
      icon: "check",
      onSelect: () => setWin("receive"),
    },
    close: {
      label: "Clore, le reste ne vient pas",
      icon: "archive",
      onSelect: () => setWin("close"),
    },
    cancel: {
      label: "Annuler la commande",
      icon: "close",
      danger: true,
      onSelect: () => setWin("cancel"),
    },
    delete: {
      label: "Supprimer",
      icon: "trash",
      danger: true,
      onSelect: () => setWin("delete"),
    },
  };

  return (
    <>
      <RowMenu
        label={`Actions sur ${o.number ?? `le brouillon pour ${o.supplier.name}`}`}
        items={orderActions(o).map((a) => items[a])}
      />
      {win === "send" && (
        <OrderMailWindow
          order={o}
          onDone={() => done(`${name} est envoyée au fournisseur.`)}
          onClose={close}
        />
      )}
      {win === "receive" && (
        <ReceiveWindow
          order={o}
          all={false}
          onDone={() => done("La réception est notée.")}
          onClose={close}
        />
      )}
      {win === "other" && (
        <ConfirmDialog
          title="Commandée autrement ?"
          confirmLabel="C'est commandé"
          danger={false}
          onConfirm={() =>
            post("ordered-other", `${name} est notée comme commandée.`)
          }
          onClose={close}
        >
          <p>
            Vous avez commandé par téléphone ou sur le site du fournisseur :
            Pilao le note, sans rien envoyer.
          </p>
        </ConfirmDialog>
      )}
      {win === "close" && (
        <ConfirmDialog
          title={`Clore la commande ${o.number ?? ""} ?`}
          confirmLabel="Clore"
          danger={false}
          onConfirm={() => post("close", `${name} est close.`)}
          onClose={close}
        >
          <p>
            Le reste ne viendra pas : il ne compte plus « en commande » dans le
            stock.
          </p>
        </ConfirmDialog>
      )}
      {win === "cancel" && (
        <ConfirmDialog
          title={`Annuler la commande ${o.number ?? ""} ?`}
          confirmLabel="Annuler la commande"
          onConfirm={() => post("cancel", `${name} est annulée.`)}
          onClose={close}
        >
          <p>
            Rien n&apos;a été reçu. Si {o.supplier.name} l&apos;a déjà,
            prévenez-le : Pilao n&apos;envoie rien.
          </p>
        </ConfirmDialog>
      )}
      {win === "delete" && (
        <ConfirmDialog
          title="Supprimer ce brouillon de commande ?"
          confirmLabel="Supprimer le brouillon"
          onConfirm={async () => {
            await apiDone(root, { method: "DELETE" });
            done("Le brouillon de commande est supprimé.");
          }}
          onClose={close}
        >
          <p>
            <strong>{o.supplier.name}</strong>, {o.lines.length} ligne(s). Rien
            n&apos;est parti chez le fournisseur.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}
