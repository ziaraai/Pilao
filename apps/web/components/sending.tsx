"use client";

import type { ReactNode } from "react";

import { Spinner } from "@/components/ui";
import { type Progress, percent } from "@/lib/big-upload";
import { fileSize } from "@/lib/dce-library";

/** How much of a file, or of a deposit, has gone. */
export function SendingBar({
  progress,
  label,
}: {
  progress: Progress;
  label: string;
}) {
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent(progress)}
      className={`h-1.5 overflow-hidden rounded-full ${progress.cut ? "bg-amber-200" : "bg-blue-200"}`}
    >
      <div
        className={`h-full rounded-full transition-[width] ${progress.cut ? "bg-amber-600" : "bg-blue-700"}`}
        style={{ width: `${percent(progress)}%` }}
      />
    </div>
  );
}

/** A DCE on its way: being sent (how much has gone, file by file), then checked by the server. */
export function OnItsWay({
  progress,
  onCancel,
  children,
}: {
  progress?: Progress;
  onCancel?: () => void;
  children: ReactNode;
}) {
  const files = progress?.files ?? [];
  return (
    <div className="space-y-2 rounded-md bg-blue-50 px-3 py-2 text-sm text-blue-900 ring-1 ring-inset ring-blue-200">
      <p className="flex items-center gap-2">
        <Spinner />
        <span className="min-w-0 flex-1 break-words">{children}</span>
        {onCancel && (
          <button
            type="button"
            className="shrink-0 font-semibold underline"
            onClick={onCancel}
          >
            Annuler
          </button>
        )}
      </p>
      {progress && <SendingBar progress={progress} label="Envoi" />}
      {files.length > 1 && (
        <ul
          aria-label="Fichiers envoyés"
          className="max-h-48 space-y-0.5 overflow-y-auto text-xs"
        >
          {files.map((f, n) => (
            <li key={`${n} ${f.name}`} className="flex justify-between gap-3">
              <span className="min-w-0 break-words">{f.name}</span>
              <span className="shrink-0 tabular-nums">
                {f.sent >= f.size
                  ? "envoyé"
                  : f.sent > 0
                    ? `${percent({ sent: f.sent, total: f.size })} %`
                    : "en attente"}
                {", "}
                {fileSize(f.size)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
