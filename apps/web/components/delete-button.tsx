"use client";

import { type ReactNode, useState } from "react";

import { ConfirmDialog } from "@/components/dialog";
import { Button, type ButtonProps } from "@/components/ui";

/** A button that asks before it deletes, archives or cuts something (ADR-102). */
export function DeleteButton({
  title,
  children,
  label = "Supprimer",
  confirmLabel = label,
  ariaLabel,
  variant = "danger",
  danger = true,
  onConfirm,
}: {
  /** The question: « Supprimer cette attestation ? ». */
  title: string;
  /** What is lost, and what stays. */
  children?: ReactNode;
  label?: string;
  confirmLabel?: string;
  ariaLabel?: string;
  variant?: ButtonProps["variant"];
  danger?: boolean;
  /** Throws when it did not work: the window says why. */
  onConfirm: () => Promise<unknown>;
}) {
  const [asking, setAsking] = useState(false);
  return (
    <>
      <Button
        type="button"
        variant={variant}
        aria-label={ariaLabel}
        onClick={() => setAsking(true)}
      >
        {label}
      </Button>
      {asking && (
        <ConfirmDialog
          title={title}
          confirmLabel={confirmLabel}
          danger={danger}
          onConfirm={onConfirm}
          onClose={() => setAsking(false)}
        >
          {children}
        </ConfirmDialog>
      )}
    </>
  );
}
