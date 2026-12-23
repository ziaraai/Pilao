/**
 * What the assistant wrote shows at once (ADR-077): the page open beside it reads its data
 * again, without a reload. One signal for the whole tab; `useApi` listens to it.
 */
const WRITTEN = "pilao:written";

export function announceWritten(): void {
  window.dispatchEvent(new Event(WRITTEN));
}

/** Gives back how to stop listening. */
export function onWritten(listener: () => void): () => void {
  window.addEventListener(WRITTEN, listener);
  return () => window.removeEventListener(WRITTEN, listener);
}
