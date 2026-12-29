/**
 * What is on the desk (ADR-106): the step of a dossier open beside the assistant, its open
 * chapter, and the passage just touched, word for word. Written by the step, read by the
 * assistant: they are far apart on the page, and neither knows the other.
 */
import { useSyncExternalStore } from "react";

export type DeskStep = "memoire" | "analyse";
export type Desk = {
  bid: string;
  step: DeskStep;
  chapter: { id: string; title: string } | null;
  /** The passage, or the line of the analysis, the next words are about. */
  about: string | null;
};

let desk: Desk | null = null;
const listeners = new Set<() => void>();
const askers = new Set<() => void>();

function set(next: Desk | null): void {
  if (next === desk) return;
  desk = next;
  for (const heard of listeners) heard();
}

export const deskNow = (): Desk | null => desk;

/** Gives back how to stop listening. */
export function onDesk(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The step says where it is; the passage stays while its chapter does. */
export function putDesk(now: Omit<Desk, "about">): void {
  const same =
    desk?.bid === now.bid &&
    desk.step === now.step &&
    desk.chapter?.id === now.chapter?.id;
  if (same && desk?.chapter?.title === now.chapter?.title) return;
  set({ ...now, about: same ? (desk?.about ?? null) : null });
}

export function leaveDesk(): void {
  set(null);
}

export function showPassage(about: string): void {
  if (desk && desk.about !== about) set({ ...desk, about });
}

export function dropAbout(): void {
  if (desk?.about) set({ ...desk, about: null });
}

/** « Changer »: this passage is the subject, and the hand goes to the assistant's field. */
export function askChange(about: string): void {
  showPassage(about);
  for (const asked of askers) asked();
}

export function onAskChange(listener: () => void): () => void {
  askers.add(listener);
  return () => askers.delete(listener);
}

/** The address said to the server with a question: the chapter open is in it. */
export function pageSaid(pathname: string, on: Desk | null): string {
  if (!on || pathname !== `/dossiers/${on.bid}`) return pathname;
  const chapter = on.chapter ? `&chapitre=${on.chapter.id}` : "";
  return `${pathname}?onglet=${on.step}${chapter}`;
}

/** A link of the conversation that leads somewhere else than what is open beside it. */
export function elsewhere(href: string, on: Desk | null): boolean {
  if (!on) return true;
  const [path, query = ""] = href.split("?");
  if (path !== `/dossiers/${on.bid}`) return true;
  const to = new URLSearchParams(query);
  const [step, chapter] = [to.get("onglet"), to.get("chapitre")];
  return (
    (step !== null && step !== on.step) ||
    (chapter !== null && chapter !== on.chapter?.id)
  );
}

export const useDesk = () => useSyncExternalStore(onDesk, deskNow, () => null);
