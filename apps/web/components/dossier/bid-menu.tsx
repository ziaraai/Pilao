"use client";

import { useState } from "react";

import { ConfirmDialog, FormDialog } from "@/components/dialog";
import type { NoticeText } from "@/components/notice";
import { type MenuItem, RowMenu } from "@/components/row-menu";
import { Button, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { BID_TABS, tabOf } from "@/lib/bids";
import { formatDateTime, fromParisInput, toParisInput } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import { BID_STATUS } from "@/lib/labels";
import type { Bid } from "@/lib/types";

type Window = "postpone" | "status" | "rename" | "delete";

const patch = (id: string, json: Partial<Bid>) =>
  api<Bid>(`/bids/${id}`, { method: "PATCH", json });

/** Put aside, or back among the others: nothing is lost, so nothing is asked. */
export function setArchived(id: string, archived: boolean): Promise<Bid> {
  return api<Bid>(`/bids/${id}/${archived ? "archive" : "restore"}`, {
    method: "POST",
  });
}

/** « ⋯ » of a dossier: the same actions in the list and on its page (ADR-102). */
export function BidMenu({
  bid,
  withStatus = true,
  onChanged,
  onDeleted,
  onNotice,
}: {
  bid: Bid;
  /** Its page already has the field « Statut ». */
  withStatus?: boolean;
  onChanged: (bid: Bid) => void;
  onDeleted: () => void;
  onNotice: (notice: NoticeText) => void;
}) {
  const [shown, setShown] = useState<Window | null>(null);
  const action = useAction();
  const archived = !!bid.archived_at;
  const close = () => setShown(null);

  async function put(aside: boolean) {
    const changed = await action.run(() => setArchived(bid.id, aside));
    if (!changed) {
      onNotice({ text: "Cela n'a pas marché. Réessayez dans un instant." });
      return;
    }
    onChanged(changed);
    onNotice({
      text: aside
        ? `« ${bid.title} » est archivé.`
        : `« ${bid.title} » est de nouveau dans « ${tabName(changed)} ».`,
      undo: aside
        ? async () => {
            const back = await action.run(() => setArchived(bid.id, false));
            if (back) onChanged(back);
          }
        : undefined,
    });
  }

  const items: MenuItem[] = archived
    ? [
        {
          label: "Remettre",
          icon: "restore",
          onSelect: () => put(false),
        },
      ]
    : [
        {
          label: "Reporter la date limite",
          icon: "planning",
          onSelect: () => setShown("postpone"),
        },
        ...(withStatus
          ? [
              {
                label: "Changer le statut",
                icon: "check",
                onSelect: () => setShown("status"),
              } as const,
            ]
          : []),
        {
          label: "Renommer",
          icon: "compose",
          onSelect: () => setShown("rename"),
        },
        { label: "Archiver", icon: "archive", onSelect: () => put(true) },
      ];
  items.push({
    label: "Supprimer",
    icon: "trash",
    danger: true,
    onSelect: () => setShown("delete"),
  });

  return (
    <>
      <RowMenu label={`Actions sur ${bid.title}`} items={items} />
      {shown === "postpone" && (
        <PostponeDialog bid={bid} onChanged={onChanged} onClose={close} />
      )}
      {shown === "status" && (
        <StatusDialog
          bid={bid}
          onChanged={(changed) => {
            onChanged(changed);
            if (tabOf(changed) !== tabOf(bid))
              onNotice({
                text: `« ${bid.title} » est maintenant dans « ${tabName(changed)} ».`,
                undo: async () => {
                  const back = await action.run(() =>
                    patch(bid.id, { status: bid.status }),
                  );
                  if (back) onChanged(back);
                },
              });
          }}
          onClose={close}
        />
      )}
      {shown === "rename" && (
        <RenameDialog bid={bid} onChanged={onChanged} onClose={close} />
      )}
      {shown === "delete" && (
        <ConfirmDialog
          title="Supprimer ce dossier ?"
          confirmLabel="Supprimer définitivement"
          extra={
            !archived && (
              <Button
                type="button"
                variant="secondary"
                onClick={() => {
                  close();
                  put(true);
                }}
              >
                Archiver plutôt
              </Button>
            )
          }
          onConfirm={async () => {
            await api(`/bids/${bid.id}`, { method: "DELETE" });
            onDeleted();
          }}
          onClose={close}
        >
          <p>
            <strong>{bid.title}</strong>
          </p>
          <p>
            Ses documents, son analyse et tout ce que Pilao a préparé seront
            effacés, sans retour possible.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}

function tabName(bid: Bid): string {
  const tab = tabOf({ status: bid.status, archived_at: bid.archived_at });
  return BID_TABS.find((t) => t.id === tab)!.label;
}

type DialogProps = {
  bid: Bid;
  onChanged: (bid: Bid) => void;
  onClose: () => void;
};

/** A window that changes a few fields of the dossier, then closes. */
function useChange({ bid, onChanged, onClose }: DialogProps) {
  const action = useAction();
  return {
    busy: action.busy,
    error: action.error,
    onClose,
    save: async (fields: Partial<Bid>) => {
      const changed = await action.run(() => patch(bid.id, fields));
      if (!changed) return;
      onChanged(changed);
      onClose();
    },
  };
}

export function PostponeDialog(props: DialogProps) {
  const { bid } = props;
  const { save, ...dialog } = useChange(props);
  const [value, setValue] = useState(toParisInput(bid.deadline_at));
  const [now] = useState(() => new Date());
  const date = fromParisInput(value);
  return (
    <FormDialog
      {...dialog}
      title={bid.deadline_at ? "Reporter la date limite" : "Date limite"}
      confirmLabel="Enregistrer"
      ready={date !== null && value !== toParisInput(bid.deadline_at)}
      onSubmit={() => save({ deadline_at: date })}
    >
      <p>
        <strong>{bid.title}</strong>
        {bid.deadline_at && (
          <>
            <br />
            Aujourd&apos;hui dans Pilao : {formatDateTime(bid.deadline_at)}.
          </>
        )}
      </p>
      <Field
        label="Nouvelle date limite (heure de Paris)"
        htmlFor="postpone-date"
        hint={
          date && new Date(date) <= now
            ? "Attention, cette date est déjà passée."
            : "Celle que l'acheteur a annoncée : Pilao ne la change pas sur sa plateforme."
        }
      >
        <Input
          id="postpone-date"
          type="datetime-local"
          autoFocus
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
      </Field>
    </FormDialog>
  );
}

const MEANING: Record<string, string> = {
  to_review: "Pas encore décidé d'y répondre",
  in_progress: "La réponse se prépare",
  submitted: "L'offre est partie, le résultat est attendu",
  won: "L'offre est retenue",
  lost: "L'offre n'est pas retenue",
  dropped: "Pas de réponse à ce marché",
};

function StatusDialog(props: DialogProps) {
  const { bid } = props;
  const { save, ...dialog } = useChange(props);
  const [value, setValue] = useState(bid.status);
  return (
    <FormDialog
      {...dialog}
      title="Changer le statut"
      confirmLabel="Enregistrer"
      ready={value !== bid.status}
      onSubmit={() => save({ status: value })}
    >
      <fieldset>
        <legend className="mb-2 font-semibold">{bid.title}</legend>
        <div className="space-y-1">
          {Object.entries(BID_STATUS).map(([key, label]) => (
            <label
              key={key}
              className="flex cursor-pointer items-start gap-3 rounded-md px-2 py-2 hover:bg-slate-50 has-checked:bg-blue-50"
            >
              <input
                type="radio"
                name="bid-new-status"
                className="mt-0.5"
                value={key}
                checked={value === key}
                onChange={() => setValue(key)}
              />
              <span>
                <span className="font-medium text-slate-900">{label}</span>
                <span className="block text-xs text-slate-500">
                  {MEANING[key]}
                </span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
    </FormDialog>
  );
}

function RenameDialog(props: DialogProps) {
  const { bid } = props;
  const { save, ...dialog } = useChange(props);
  const [title, setTitle] = useState(bid.title);
  const [buyer, setBuyer] = useState(bid.buyer_name ?? "");
  const changes: Partial<Bid> = {};
  if (title.trim() !== bid.title) changes.title = title.trim();
  if (buyer.trim() !== (bid.buyer_name ?? ""))
    changes.buyer_name = buyer.trim() || null;
  return (
    <FormDialog
      {...dialog}
      title="Renommer le dossier"
      confirmLabel="Enregistrer"
      ready={title.trim() !== "" && Object.keys(changes).length > 0}
      onSubmit={() => save(changes)}
    >
      <Field label="Intitulé" htmlFor="rename-title">
        <Input
          id="rename-title"
          autoFocus
          maxLength={300}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </Field>
      <Field
        label={bid.kind === "consultation" ? "Client" : "Acheteur"}
        htmlFor="rename-buyer"
      >
        <Input
          id="rename-buyer"
          maxLength={300}
          value={buyer}
          onChange={(e) => setBuyer(e.target.value)}
        />
      </Field>
    </FormDialog>
  );
}
