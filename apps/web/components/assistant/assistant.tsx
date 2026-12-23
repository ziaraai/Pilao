"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import {
  Composer,
  Failed,
  RoundButton,
  Said,
  Thinking,
  Welcome,
} from "@/components/assistant/parts";
import { useConversation } from "@/components/assistant/use-conversation";
import { Icon } from "@/components/icon";
import {
  ideas,
  inApp,
  type AssistantAnswer,
  type AssistantCard,
} from "@/lib/assistant";

/** Room for the page and the conversation side by side (Tailwind's `xl`). */
const beside = () => window.matchMedia("(min-width: 1280px)").matches;

/**
 * The assistant (ADR-070): a bubble on every page, a conversation beside the page. The screen it
 * opens shows on the left while the conversation stays; on a smaller screen the conversation
 * makes room and leaves its answer above the bubble.
 */
export function Assistant({
  userId,
  modules,
  seesPrices,
  wide,
  onWide,
}: {
  userId: string;
  modules: string[];
  seesPrices: boolean;
  wide: boolean;
  onWide: (wide: boolean) => void;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const talk = useConversation(userId);
  const { open, setOpen, turns, busy, loading, failed } = talk;
  const [draft, setDraft] = useState("");
  const [note, setNote] = useState<string | null>(null); // an answer said while closed
  const field = useRef<HTMLTextAreaElement>(null);
  const bubble = useRef<HTMLButtonElement>(null);
  const now = useRef({ open, pathname });
  useEffect(() => {
    now.current = { open, pathname };
  }, [open, pathname]);

  function show() {
    setNote(null);
    setOpen(true);
    // on a phone the keyboard would hide the conversation: it comes at the first touch
    if (beside()) requestAnimationFrame(() => field.current?.focus());
  }

  function close() {
    setOpen(false);
    onWide(false);
    requestAnimationFrame(() => bubble.current?.focus());
  }

  /** The conversation makes room for the page: beside it, or folded with its last words. */
  function makeRoom(words: string | null) {
    if (beside()) {
      onWide(false);
      return;
    }
    setOpen(false);
    setNote(words);
  }

  function act(answer: AssistantAnswer | null, from: string) {
    if (!answer) return;
    if (!now.current.open) {
      setNote(answer.text); // closed while it was looking: nothing moves under the person
      return;
    }
    const screen = inApp(answer.open);
    if (!screen || now.current.pathname !== from) return;
    makeRoom(answer.text);
    router.push(screen);
  }

  async function send(text: string) {
    setDraft("");
    act(await talk.ask(text, pathname), pathname);
  }

  function removed(card: AssistantCard, list: string) {
    talk.removed(card);
    if (pathname === card.href) router.replace(list);
  }

  const started = turns.length > 0;
  return (
    <>
      {!open && (
        <div className="fixed right-4 bottom-4 z-30 flex flex-col items-end gap-2 sm:right-5 sm:bottom-5 print:hidden">
          {note && (
            <div className="flex w-[min(22rem,calc(100vw-2rem))] items-start gap-1 rounded-2xl border border-slate-200 bg-white p-1.5 pl-4 shadow-lg">
              <button
                type="button"
                onClick={show}
                className="min-w-0 flex-1 py-2 text-left text-[15px] text-slate-900"
              >
                <span role="status" className="line-clamp-4">
                  {note}
                </span>
                <span className="mt-1 block text-sm font-semibold text-brand-navy">
                  Continuer la conversation
                </span>
              </button>
              <RoundButton
                icon="close"
                label="Fermer la réponse"
                onClick={() => setNote(null)}
              />
            </div>
          )}
          <button
            ref={bubble}
            type="button"
            aria-label="Ouvrir l'assistant"
            onClick={show}
            className="flex h-14 min-w-14 items-center justify-center gap-2 rounded-full bg-brand-navy text-white shadow-[0_6px_20px_rgba(1,24,68,0.24)] hover:bg-[#0a2a63] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-navy lg:pr-5 lg:pl-4"
          >
            <Icon name="assistant" className="h-6 w-6" />
            <span className="hidden text-[15px] font-semibold lg:inline">
              Assistant
            </span>
          </button>
        </div>
      )}
      <section
        role="dialog"
        aria-label="Assistant"
        onKeyDown={(e) => {
          if (e.key === "Escape") close();
        }}
        className={`${open ? "flex" : "hidden"} fixed inset-x-0 top-0 z-50 h-dvh flex-col bg-white sm:left-auto sm:w-[26rem] sm:border-l sm:border-slate-200 sm:shadow-xl xl:sticky xl:inset-x-auto xl:z-auto xl:shadow-none ${wide ? "xl:w-auto xl:min-w-0 xl:flex-1" : "xl:w-96 xl:shrink-0"} print:hidden`}
      >
        <header className="flex items-center pt-2.5 pr-2.5 pb-1.5 pl-5">
          <h2 className="mr-auto text-base font-semibold text-slate-900">
            Assistant
          </h2>
          <RoundButton
            icon="compose"
            label="Nouvelle conversation"
            disabled={busy || !started}
            onClick={() => {
              talk.restart();
              field.current?.focus();
            }}
          />
          <RoundButton
            icon={wide ? "shrink" : "expand"}
            label={wide ? "Réduire" : "Agrandir"}
            onClick={() => onWide(!wide)}
            className="hidden xl:grid"
          />
          <RoundButton icon="close" label="Fermer" onClick={close} />
        </header>
        {/* column-reverse keeps the last words in sight as the conversation grows */}
        <div className="flex min-h-0 flex-1 flex-col-reverse overflow-y-auto overscroll-contain">
          <div
            role="log"
            aria-label="Conversation"
            className="@container mx-auto flex min-h-full w-full max-w-3xl shrink-0 flex-col gap-5 px-5 pt-3 pb-6"
          >
            {!started && !loading && !failed && (
              <Welcome
                ideas={ideas(modules, seesPrices)}
                onPick={(idea) => {
                  if (idea.sent) {
                    void send(idea.text);
                    return;
                  }
                  setDraft(idea.text);
                  field.current?.focus();
                }}
              />
            )}
            {turns.map((turn, i) => (
              <Said
                key={i}
                turn={turn}
                onOpen={() => makeRoom(turn.text)}
                onRemoved={removed}
              />
            ))}
            {busy && <Thinking />}
            {failed && !busy && (
              <Failed
                message={failed}
                onRetry={
                  turns.at(-1)?.kind === "user"
                    ? async () => act(await talk.retry(pathname), pathname)
                    : null
                }
              />
            )}
          </div>
        </div>
        <div className="mx-auto w-full max-w-3xl px-4 pb-4">
          <Composer
            value={draft}
            onChange={setDraft}
            onSend={() => void send(draft)}
            busy={busy || loading}
            field={field}
          />
          <p className="mt-2.5 text-center text-xs text-slate-600">
            L&apos;assistant prépare des brouillons. Rien n&apos;est envoyé sans
            vous.
          </p>
        </div>
      </section>
    </>
  );
}
