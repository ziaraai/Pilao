"use client";

import { useCallback, useRef, useState } from "react";

import { type Progress, sendInParts } from "./big-upload";
import { useLeaveWarning } from "./hooks";

type Sent = Pick<
  Parameters<typeof sendInParts>[0],
  "start" | "root" | "files" | "json"
>;

/** The files of a dossier on their way: how much has gone, and « Annuler » (a cut is not an end:
 * it tries again until the connection is back). */
export function useSending() {
  const [progress, setProgress] = useState<Progress | null>(null);
  const stop = useRef<AbortController | null>(null);
  useLeaveWarning(progress !== null);
  /** The upload once everything has arrived; nothing when it was cancelled. */
  const send = useCallback(async (sent: Sent): Promise<string | undefined> => {
    const { signal } = (stop.current = new AbortController());
    try {
      return await sendInParts({ ...sent, onProgress: setProgress, signal });
    } catch (err) {
      if (signal.aborted) return undefined;
      throw err;
    } finally {
      setProgress(null);
    }
  }, []);
  const cancel = useCallback(() => stop.current?.abort(), []);
  return { progress, send, cancel };
}
