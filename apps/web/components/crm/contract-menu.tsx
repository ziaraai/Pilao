"use client";

import { useState } from "react";

import { type MenuProps, useMenu } from "@/components/crm/menu-tools";
import { ConfirmDialog } from "@/components/dialog";
import { type MenuItem, RowMenu } from "@/components/row-menu";
import { api, apiDone } from "@/lib/api";
import { type ContractAction, contractActions } from "@/lib/crm";
import type { ContractStatus, CrmContract } from "@/lib/types";

const setStatus = (id: string, status: ContractStatus) =>
  api<CrmContract>(`/crm/contracts/${id}/status`, {
    method: "PUT",
    json: { status },
  });

/** « ⋯ » of a contract, the same in the list and on its page (ADR-103). Only for an account
 * that sees the prices. */
export function ContractMenu({
  contract: c,
  onEdit,
  onDeleted,
  ...props
}: {
  contract: Pick<CrmContract, "id" | "number" | "status" | "client_name">;
  onEdit: () => void;
  onDeleted: () => void;
} & MenuProps) {
  const [win, setWin] = useState<"stop" | "delete" | null>(null);
  const { now } = useMenu(props);
  const close = () => setWin(null);
  const back = () => setStatus(c.id, c.status);

  const items: Record<ContractAction, MenuItem> = {
    edit: { label: "Modifier", icon: "compose", onSelect: onEdit },
    pause: {
      label: "Mettre en pause",
      icon: "pause",
      onSelect: () =>
        now(
          () => setStatus(c.id, "paused"),
          `Le contrat ${c.number} est en pause : ses passages à venir sont retirés.`,
          back,
        ),
    },
    resume: {
      label: "Reprendre",
      icon: "restore",
      onSelect: () =>
        now(
          () => setStatus(c.id, "active"),
          `Le contrat ${c.number} est actif : ses passages sont planifiés.`,
          back,
        ),
    },
    stop: {
      label: "Arrêter le contrat",
      icon: "close",
      onSelect: () => setWin("stop"),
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
        label={`Actions sur le contrat ${c.number}`}
        items={contractActions(c.status).map((a) => items[a])}
      />
      {win === "stop" && (
        <ConfirmDialog
          title={`Arrêter le contrat ${c.number} ?`}
          confirmLabel="Arrêter le contrat"
          danger={false}
          onConfirm={async () => {
            await setStatus(c.id, "stopped");
            props.onChanged();
            props.onNotice({ text: `Le contrat ${c.number} est arrêté.` });
          }}
          onClose={close}
        >
          <p>
            <strong>{c.client_name}</strong>
          </p>
          <p>
            Ses passages à venir sont retirés et Pilao ne prépare plus ses
            factures. Son historique reste, et vous pouvez le reprendre.
          </p>
        </ConfirmDialog>
      )}
      {win === "delete" && (
        <ConfirmDialog
          title={`Supprimer le contrat ${c.number} ?`}
          confirmLabel="Supprimer définitivement"
          onConfirm={async () => {
            await apiDone(`/crm/contracts/${c.id}`, { method: "DELETE" });
            onDeleted();
          }}
          onClose={close}
        >
          <p>
            <strong>{c.client_name}</strong>
          </p>
          <p>
            Pour un contrat créé par erreur : ses passages prévus et ses
            brouillons de facture sont effacés avec lui. Un contrat qui a déjà
            servi s&apos;arrête, il ne se supprime pas.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}
