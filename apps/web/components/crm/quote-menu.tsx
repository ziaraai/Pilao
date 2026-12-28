"use client";

import { useState } from "react";

import { QuoteMailWindow } from "@/components/crm/mail-window";
import { type MenuProps, useMenu } from "@/components/crm/menu-tools";
import { ConfirmDialog, FormDialog } from "@/components/dialog";
import { type MenuItem, RowMenu } from "@/components/row-menu";
import { Field, Select } from "@/components/ui";
import { api, apiDone } from "@/lib/api";
import { LOST_REASONS, type QuoteAction, quoteActions } from "@/lib/crm";
import { useAction } from "@/lib/hooks";
import type { CrmQuote, LostReason, QuoteStage } from "@/lib/types";

const setStage = (
  id: string,
  stage: QuoteStage,
  lost_reason: LostReason | null = null,
) =>
  api<CrmQuote>(`/crm/quotes/${id}/stage`, {
    method: "PUT",
    json: { stage, lost_reason },
  });

/** « Pourquoi est-il perdu ? », asked wherever a quote is marked as lost. */
export function LoseQuoteDialog({
  quote,
  onDone,
  onClose,
}: {
  quote: Pick<CrmQuote, "id" | "number">;
  onDone: (quote: CrmQuote) => void;
  onClose: () => void;
}) {
  const [reason, setReason] = useState<LostReason | "">("");
  const action = useAction();
  return (
    <FormDialog
      title={`Devis ${quote.number} : perdu ou sans suite`}
      confirmLabel="Marquer comme perdu"
      ready={reason !== ""}
      busy={action.busy}
      error={action.error}
      onSubmit={async () => {
        const next = await action.run(() =>
          setStage(quote.id, "lost", reason || null),
        );
        if (!next) return;
        onDone(next);
        onClose();
      }}
      onClose={onClose}
    >
      <Field label="Pourquoi est-il perdu ?" htmlFor="lost-reason">
        <Select
          id="lost-reason"
          autoFocus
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
    </FormDialog>
  );
}

/** « Remettre en brouillon »: what it takes away is said first. ``signed``: unknown in a list. */
export function RedraftQuoteDialog({
  quote,
  signed,
  onDone,
  onClose,
}: {
  quote: Pick<CrmQuote, "id" | "number">;
  signed?: boolean;
  onDone: (quote: CrmQuote) => void;
  onClose: () => void;
}) {
  return (
    <ConfirmDialog
      title={`Remettre le devis ${quote.number} en brouillon ?`}
      confirmLabel="Remettre en brouillon"
      danger={false}
      onConfirm={async () => onDone(await setStage(quote.id, "draft"))}
      onClose={onClose}
    >
      <p>Vous pourrez le modifier, puis il faudra le renvoyer au client.</p>
      {signed !== false && (
        <p>
          {signed
            ? "Le client a signé ce devis : il"
            : "Si le client l'a signé en ligne, il"}{" "}
          devra le signer de nouveau. La copie signée est gardée.
        </p>
      )}
    </ConfirmDialog>
  );
}

type Window = "send" | "accept" | "lose" | "redraft" | "delete";

/** « ⋯ » of a quote (ADR-103): what its stage allows, from the list. */
export function QuoteMenu({
  quote,
  ...props
}: { quote: CrmQuote } & MenuProps) {
  const { onChanged, onNotice } = props;
  const [win, setWin] = useState<Window | null>(null);
  const { now, make, see, go } = useMenu(props);
  const root = `/crm/quotes/${quote.id}`;
  const close = () => setWin(null);
  const done = (text: string) => {
    onChanged();
    onNotice({ text });
  };

  const items: Record<QuoteAction, MenuItem> = {
    see: {
      label: "Voir le PDF",
      icon: "documents",
      onSelect: () => see(`${root}/download`),
    },
    send: {
      label:
        quote.stage === "draft" ? "Envoyer par e-mail" : "Renvoyer par e-mail",
      icon: "send",
      onSelect: () => setWin("send"),
    },
    mark_sent: {
      label: "Marquer comme envoyé",
      icon: "external",
      onSelect: () =>
        now(
          () => setStage(quote.id, "sent"),
          `Le devis ${quote.number} est marqué comme envoyé.`,
          () => setStage(quote.id, "draft"),
        ),
    },
    accept: {
      label: "Accepté par le client",
      icon: "check",
      onSelect: () => setWin("accept"),
    },
    lose: {
      label: "Perdu ou sans suite",
      icon: "close",
      onSelect: () => setWin("lose"),
    },
    contract: {
      label: quote.contract_id ? "Voir le contrat" : "Créer le contrat",
      icon: "contracts",
      onSelect: () =>
        quote.contract_id
          ? go(`/crm/contrats/${quote.contract_id}`)
          : make(`${root}/contract`, "/crm/contrats"),
    },
    project: {
      label: "Planifier le chantier",
      icon: "projects",
      onSelect: () => make(`${root}/project`, "/crm/chantiers"),
    },
    copy: {
      label: "Copier en brouillon",
      icon: "copy",
      onSelect: () =>
        make(`${root}/copy`, "/crm/devis", { client_id: quote.client_id }),
    },
    redraft: {
      label: "Remettre en brouillon",
      icon: "restore",
      onSelect: () => setWin("redraft"),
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
        label={`Actions sur le devis ${quote.number}`}
        items={quoteActions(quote).map((a) => items[a])}
      />
      {win === "send" && (
        <QuoteMailWindow
          quote={quote}
          onDone={() => done(`Le devis ${quote.number} est envoyé.`)}
          onClose={close}
        />
      )}
      {win === "accept" && (
        <ConfirmDialog
          title={`Le client a accepté le devis ${quote.number} ?`}
          confirmLabel="Oui, il est accepté"
          danger={false}
          onConfirm={async () => {
            await setStage(quote.id, "accepted");
            done(`Le devis ${quote.number} est accepté.`);
          }}
          onClose={close}
        >
          <p>
            Vous pourrez ensuite créer son contrat, planifier le chantier ou le
            facturer.
          </p>
        </ConfirmDialog>
      )}
      {win === "lose" && (
        <LoseQuoteDialog
          quote={quote}
          onDone={() =>
            done(`Le devis ${quote.number} est marqué comme perdu.`)
          }
          onClose={close}
        />
      )}
      {win === "redraft" && (
        <RedraftQuoteDialog
          quote={quote}
          onDone={() => done(`Le devis ${quote.number} est en brouillon.`)}
          onClose={close}
        />
      )}
      {win === "delete" && (
        <ConfirmDialog
          title={`Supprimer le brouillon ${quote.number} ?`}
          confirmLabel="Supprimer le brouillon"
          onConfirm={async () => {
            await apiDone(root, { method: "DELETE" });
            done(`Le brouillon ${quote.number} est supprimé.`);
          }}
          onClose={close}
        >
          <p>
            Le brouillon et ses documents sont effacés, sans retour possible.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}
