"use client";

import { useRouter } from "next/navigation";

import type { Notify } from "@/components/notice";
import { api, apiDone, errorMessage } from "@/lib/api";
import type { FileLink } from "@/lib/types";

export type MenuProps = {
  /** Something changed: read the list, or the page, again. */
  onChanged: () => void;
  onNotice: Notify;
};

/** What the « ⋯ » menus of the CRM share: do it and say it, or say why it did not work. */
export function useMenu({ onChanged, onNotice }: MenuProps) {
  const router = useRouter();

  async function now(
    fn: () => Promise<unknown>,
    text: string,
    undo?: () => Promise<unknown>,
  ): Promise<void> {
    try {
      await fn();
    } catch (err) {
      onNotice({ text: errorMessage(err) });
      return;
    }
    onChanged();
    onNotice({
      text,
      undo: undo && (() => void now(undo, "C'est annulé.")),
    });
  }

  /** Make something (a copy, a contract), then open its page. */
  async function make(path: string, screen: string, json: object = {}) {
    try {
      const made = await api<{ id: string }>(path, { method: "POST", json });
      router.push(`${screen}/${made.id}`);
    } catch (err) {
      onNotice({ text: errorMessage(err) });
    }
  }

  /** The PDF of a record, in the reader. */
  async function see(path: string) {
    try {
      const json = { format: "pdf" };
      const file = await api<FileLink>(path, { method: "POST", json });
      router.push(`/fichier/${file.file_id}`);
    } catch (err) {
      onNotice({ text: errorMessage(err) });
    }
  }

  /** Archived at once: « Annuler » and « Remettre » bring it back. */
  const archive = (path: string, text: string) =>
    now(
      () => apiDone(path, { method: "DELETE" }),
      text,
      () => api(`${path}/restore`, { method: "POST" }),
    );
  const restore = (path: string, text: string) =>
    now(() => api(`${path}/restore`, { method: "POST" }), text);

  return { now, make, see, archive, restore, go: router.push };
}
