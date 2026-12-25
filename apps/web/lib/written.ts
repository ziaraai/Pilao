import { forgetReadings } from "./api";

/**
 * What the assistant wrote shows at once (ADR-077): the page open beside it reads its data
 * again, without a reload. One signal for the whole tab; `useApi` listens to it.
 */
const WRITTEN = "pilao:written";

export function announceWritten(): void {
  forgetReadings(); // one under way may have been read before
  window.dispatchEvent(new Event(WRITTEN));
}

/** Gives back how to stop listening. */
export function onWritten(listener: () => void): () => void {
  window.addEventListener(WRITTEN, listener);
  return () => window.removeEventListener(WRITTEN, listener);
}

/** A question asked from a page (« Demander à l'assistant »): the conversation opens with it. */
const ASKED = "pilao:asked";

export function askAssistant(question: string): void {
  window.dispatchEvent(new CustomEvent(ASKED, { detail: question }));
}

/** Gives back how to stop listening. */
export function onAsked(listener: (question: string) => void): () => void {
  const heard = (e: Event) => listener((e as CustomEvent<string>).detail);
  window.addEventListener(ASKED, heard);
  return () => window.removeEventListener(ASKED, heard);
}
