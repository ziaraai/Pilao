"use client";

import { useState } from "react";

import { type MenuProps, useMenu } from "@/components/crm/menu-tools";
import { ConfirmDialog } from "@/components/dialog";
import { type MenuItem, RowMenu } from "@/components/row-menu";
import { api, apiDone } from "@/lib/api";
import { type ProjectAction, projectActions } from "@/lib/crm-execution";
import type { CrmProject } from "@/lib/types";

const post = (id: string, step: "finish" | "cancel" | "reopen") =>
  api<CrmProject>(`/crm/projects/${id}/${step}`, { method: "POST" });

/** « Terminer » or « Annuler le chantier »: what happens to its dates is said first. */
export function EndProjectDialog({
  project: p,
  how,
  onDone,
  onClose,
}: {
  project: Pick<CrmProject, "id" | "title" | "client_name">;
  how: "finish" | "cancel";
  onDone: () => void;
  onClose: () => void;
}) {
  const label =
    how === "finish" ? "Terminer le chantier" : "Annuler le chantier";
  return (
    <ConfirmDialog
      title={`${label} ?`}
      confirmLabel={label}
      danger={how === "cancel"}
      onConfirm={async () => {
        await post(p.id, how);
        onDone();
      }}
      onClose={onClose}
    >
      <p>
        <strong>{p.title}</strong>, {p.client_name}
      </p>
      <p>
        {how === "finish"
          ? "Les dates pointées sont marquées faites, les autres sont annulées."
          : "Ses dates à venir sont annulées."}{" "}
        Vous pourrez le rouvrir.
      </p>
    </ConfirmDialog>
  );
}

/** « ⋯ » of a one-off work, the same in the list and on its page (ADR-103). */
export function ProjectMenu({
  project: p,
  onEdit,
  onDeleted,
  ...props
}: {
  project: Pick<CrmProject, "id" | "title" | "status" | "client_name">;
  onEdit: () => void;
  onDeleted: () => void;
} & MenuProps) {
  const [win, setWin] = useState<"finish" | "cancel" | "delete" | null>(null);
  const { now } = useMenu(props);
  const close = () => setWin(null);

  const items: Record<ProjectAction, MenuItem> = {
    edit: { label: "Modifier", icon: "compose", onSelect: onEdit },
    finish: {
      label: "Terminer le chantier",
      icon: "check",
      onSelect: () => setWin("finish"),
    },
    cancel: {
      label: "Annuler le chantier",
      icon: "close",
      onSelect: () => setWin("cancel"),
    },
    reopen: {
      label: "Rouvrir le chantier",
      icon: "restore",
      onSelect: () =>
        now(
          () => post(p.id, "reopen"),
          `« ${p.title} » est rouvert, avec ses dates à venir.`,
        ),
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
        label={`Actions sur ${p.title}`}
        items={projectActions(p.status).map((a) => items[a])}
      />
      {(win === "finish" || win === "cancel") && (
        <EndProjectDialog
          project={p}
          how={win}
          onDone={() => {
            props.onChanged();
            props.onNotice({
              text: `« ${p.title} » est ${win === "finish" ? "terminé" : "annulé"}.`,
              undo: () => void now(() => post(p.id, "reopen"), "C'est annulé."),
            });
          }}
          onClose={close}
        />
      )}
      {win === "delete" && (
        <ConfirmDialog
          title="Supprimer ce chantier ?"
          confirmLabel="Supprimer définitivement"
          onConfirm={async () => {
            await apiDone(`/crm/projects/${p.id}`, { method: "DELETE" });
            onDeleted();
          }}
          onClose={close}
        >
          <p>
            <strong>{p.title}</strong>, {p.client_name}
          </p>
          <p>
            Pour un chantier créé par erreur : ses dates prévues sont effacées
            avec lui. Un chantier qui a des heures, une facture ou une commande
            se termine ou s&apos;annule, il ne se supprime pas.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}
