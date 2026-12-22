"use client";

import type { ReactNode } from "react";

import { Spinner } from "@/components/ui";
import { type Progress, percent } from "@/lib/big-upload";

/** A DCE on its way: being sent (with how much has gone), then checked by the server. */
export function OnItsWay({
  progress,
  children,
}: {
  progress?: Progress;
  children: ReactNode;
}) {
  return (
    <div className="space-y-2 rounded-md bg-blue-50 px-3 py-2 text-sm text-blue-900 ring-1 ring-inset ring-blue-200">
      <p className="flex items-center gap-2">
        <Spinner />
        <span className="min-w-0 break-words">{children}</span>
      </p>
      {progress && (
        <div
          role="progressbar"
          aria-label="Envoi"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent(progress)}
          className="h-1.5 overflow-hidden rounded-full bg-blue-200"
        >
          <div
            className="h-full rounded-full bg-blue-700 transition-[width]"
            style={{ width: `${percent(progress)}%` }}
          />
        </div>
      )}
    </div>
  );
}
