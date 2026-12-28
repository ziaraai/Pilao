"use client";

import { type ReactNode, useState } from "react";

import { FormDialog } from "@/components/dialog";
import { Field, Input, Textarea } from "@/components/ui";
import { useAdminAction } from "@/lib/admin-auth";

export type DialogInput = { name: string; code: string; reason: string };

/**
 * A confirmation window for the actions of the administration. Asks, when needed, for the company's name typed
 * again, the authenticator code, or a reason. Closes itself once ``onConfirm`` succeeded.
 */
export function ConfirmDialog({
  title,
  children,
  confirmLabel,
  danger = false,
  needsName,
  needsCode = false,
  needsReason = false,
  onConfirm,
  onClose,
}: {
  title: string;
  children?: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  /** The company's name, to be typed again. */
  needsName?: string;
  needsCode?: boolean;
  needsReason?: boolean;
  onConfirm: (input: DialogInput) => Promise<unknown>;
  onClose: () => void;
}) {
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [reason, setReason] = useState("");
  const action = useAdminAction();

  const ready =
    (!needsName || name.trim().length > 0) &&
    (!needsCode || code.trim().length > 0) &&
    (!needsReason || reason.trim().length > 0);

  async function onSubmit() {
    const done = await action.run(async () => {
      await onConfirm({ name, code, reason });
      return true;
    });
    if (done) onClose();
  }

  return (
    <FormDialog
      title={title}
      confirmLabel={confirmLabel}
      danger={danger}
      ready={ready}
      busy={action.busy}
      error={action.error}
      onSubmit={onSubmit}
      onClose={onClose}
    >
      {children}
      {needsReason && (
        <Field
          label="Raison"
          htmlFor="dialog-reason"
          hint="Visible seulement dans l'administration et le journal."
        >
          <Textarea
            id="dialog-reason"
            rows={3}
            maxLength={500}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            required
          />
        </Field>
      )}
      {needsName && (
        <Field
          label={`Recopiez le nom de l'entreprise : ${needsName}`}
          htmlFor="dialog-name"
        >
          <Input
            id="dialog-name"
            autoComplete="off"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
        </Field>
      )}
      {needsCode && (
        <Field
          label="Code de l'application d'authentification"
          htmlFor="dialog-code"
          hint="Les 6 chiffres affichés sur votre téléphone, ou un code de secours."
        >
          <Input
            id="dialog-code"
            autoComplete="one-time-code"
            autoCapitalize="none"
            spellCheck={false}
            value={code}
            onChange={(e) => setCode(e.target.value)}
            required
          />
        </Field>
      )}
    </FormDialog>
  );
}
