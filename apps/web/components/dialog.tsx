"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";

import { Alert, Button } from "@/components/ui";
import { useAction } from "@/lib/hooks";

/**
 * The window of an action: a native modal ``<dialog>`` (the focus stays inside, Échap closes
 * it), « Annuler » then the action. The first field is focused, or « Annuler » when there is
 * none: « Entrée » pressed too fast loses nothing.
 */
export function FormDialog({
  title,
  children,
  confirmLabel,
  danger = false,
  ready = true,
  busy,
  error,
  extra,
  onSubmit,
  onClose,
}: {
  title: string;
  children?: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  ready?: boolean;
  busy: boolean;
  error: string | null;
  /** Another way out, beside « Annuler ». */
  extra?: ReactNode;
  onSubmit: () => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);

  return (
    <dialog
      ref={ref}
      aria-label={title}
      onClose={onClose}
      className="w-[min(32rem,calc(100vw-2rem))] rounded-lg p-0 text-left shadow-xl backdrop:bg-slate-900/50"
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          e.stopPropagation(); // the window can be opened from inside another form
          onSubmit();
        }}
        className="space-y-4 p-5"
        noValidate
      >
        <h2 className="text-lg font-bold text-brand-navy">{title}</h2>
        {children && (
          <div className="space-y-3 text-sm text-slate-700">{children}</div>
        )}
        {error && <Alert tone="danger">{error}</Alert>}
        <div className="flex flex-wrap justify-end gap-3">
          <Button type="button" variant="ghost" onClick={onClose}>
            Annuler
          </Button>
          {extra}
          <Button
            type="submit"
            variant={danger ? "danger" : "primary"}
            busy={busy}
            disabled={!ready}
          >
            {confirmLabel}
          </Button>
        </div>
      </form>
    </dialog>
  );
}

/** « Supprimer « … » ? »: the question before what cannot be undone (ADR-102). Closes itself
 * once ``onConfirm`` succeeded, says why otherwise. */
export function ConfirmDialog({
  title,
  children,
  confirmLabel = "Supprimer",
  danger = true,
  extra,
  onConfirm,
  onClose,
}: {
  title: string;
  children?: ReactNode;
  confirmLabel?: string;
  danger?: boolean;
  extra?: ReactNode;
  onConfirm: () => Promise<unknown>;
  onClose: () => void;
}) {
  const action = useAction();
  return (
    <FormDialog
      title={title}
      confirmLabel={confirmLabel}
      danger={danger}
      busy={action.busy}
      error={action.error}
      extra={extra}
      onSubmit={async () => {
        const done = await action.run(async () => {
          await onConfirm();
          return true;
        });
        if (done) onClose();
      }}
      onClose={onClose}
    >
      {children}
    </FormDialog>
  );
}

export type Question = {
  title: string;
  /** What is lost, and what stays. */
  text?: ReactNode;
  confirmLabel?: string;
  danger?: boolean;
  /** Throws when it did not work: the window says why. */
  onConfirm: () => unknown;
};

/** Pilao's own question, in place of the browser's: how to ask it, and where it shows. */
export function useQuestion(): [(question: Question) => void, ReactNode] {
  const [question, setQuestion] = useState<Question | null>(null);
  return [
    setQuestion,
    question && (
      <ConfirmDialog
        key="question"
        title={question.title}
        confirmLabel={question.confirmLabel}
        danger={question.danger}
        onConfirm={async () => question.onConfirm()}
        onClose={() => setQuestion(null)}
      >
        {question.text}
      </ConfirmDialog>
    ),
  ];
}
