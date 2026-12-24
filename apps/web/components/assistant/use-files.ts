"use client";

import { useState } from "react";

import { api, errorMessage } from "@/lib/api";
import type { AssistantCard } from "@/lib/assistant";
import { fileCard, join, type Joined } from "@/lib/assistant-files";
import { isPhoto, lightPhoto } from "@/lib/photos";
import type { QuoteImport } from "@/lib/types";

/** The quotes joined to the next question. They leave with it, one after the other; when the
 * connection cuts, those that arrived are not sent (nor paid) again. */
export function useFiles(onSpent: () => void) {
  const [joined, setJoined] = useState<Joined[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  function add(files: File[]) {
    if (files.length === 0 || sending) return;
    const next = join(joined, files);
    setJoined(next.joined);
    setProblem(next.refused);
  }

  function remove(one: Joined) {
    setJoined((before) => before.filter((j) => j !== one));
    setProblem(null);
  }

  /** Their cards once they are all there; null when one did not arrive (`problem` says why). */
  async function deposit(): Promise<AssistantCard[] | null> {
    if (joined.length === 0) return [];
    setSending(true);
    setProblem(null);
    const cards: AssistantCard[] = [];
    try {
      for (const one of joined) {
        const card = one.card ?? fileCard(await sent(one.files));
        cards.push(card);
        setJoined((before) =>
          before.map((j) => (j === one ? { ...j, card } : j)),
        );
      }
      setJoined([]);
      return cards;
    } catch (err) {
      setProblem(errorMessage(err));
      return null;
    } finally {
      setSending(false);
      onSpent();
    }
  }

  return { joined, problem, sending, add, remove, deposit };
}

async function sent(files: File[]): Promise<QuoteImport> {
  const form = new FormData();
  for (const file of files)
    form.append("files", isPhoto(file) ? await lightPhoto(file) : file);
  return api<QuoteImport>("/crm/quote-imports", { form });
}
