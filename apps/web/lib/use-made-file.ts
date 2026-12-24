"use client";

import { useRouter } from "next/navigation";

import { api } from "./api";
import { useAction } from "./hooks";
import type { FileLink } from "./types";

/** A document Pilao made (a quote, an invoice, a filled price file): seen in the reader, or
 * downloaded. `path` gives its link. */
export function useMadeFile(path: string) {
  const router = useRouter();
  const { busy, error, run } = useAction();
  const link = (json: object) =>
    run(() => api<FileLink>(path, { method: "POST", json }));
  return {
    busy,
    error,
    see: async (json: object = { format: "pdf" }) => {
      const made = await link(json);
      if (made) router.push(`/fichier/${made.file_id}`);
    },
    save: async (json: object = { format: "pdf" }) => {
      const made = await link(json);
      if (made) window.location.assign(made.url);
    },
  };
}
