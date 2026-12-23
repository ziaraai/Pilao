"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import {
  Composer,
  Failed,
  Listening,
  RoundButton,
  Said,
  Thinking,
  Welcome,
} from "@/components/assistant/parts";
import { useConversation } from "@/components/assistant/use-conversation";
import { useVoice } from "@/components/assistant/use-voice";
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
  const box = useRef<HTMLElement>(null);
  const voice = useVoice();
  const now = useRef({ open, pathname });
  useEffect(() => {
    now.current = { open, pathname };
  }, [open, pathname]);

  const { state: speaking } = voice;
  useEffect(() => {
    const dialog = box.current;
    if (speaking === "off" || !dialog) return;
    // the bar changes: the keyboard stays in the conversation, « Échap » included
    return () => {
      requestAnimationFrame(() => {
        if (document.activeElement === document.body) dialog.focus();
      });
    };
  }, [speaking]);

  function show() {
    setNote(null);
    setOpen(true);
    // on a phone the keyboard would hide the conversation: it comes at the first touch
    if (beside()) requestAnimationFrame(() => field.current?.focus());
  }

  function close() {
    voice.cancel();
    voice.stopReading();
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
    voice.cancel(); // written after all: nothing more to say about the microphone
    voice.stopReading();
    setDraft("");
    act(await talk.ask(text, pathname), pathname);
  }

  function listen() {
    show();
    voice.listen((text) => void say(text));
    requestAnimationFrame(() => box.current?.focus()); // « Échap » gives the question up
  }

  /** A question said aloud, after the words already in the bar: its answer is read too. */
  async function say(text: string) {
    const from = now.current.pathname;
    setDraft("");
    const answer = await talk.ask(`${draft} ${text}`, from, true);
    if (answer && now.current.open) voice.answer(answer.id);
    act(answer, from);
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
              <div className="flex flex-col">
                <RoundButton
                  icon="close"
                  label="Fermer la réponse"
                  onClick={() => {
                    voice.stopReading();
                    setNote(null);
                  }}
                />
                {voice.reading ? (
                  <RoundButton
                    icon="stop"
                    label="Arrêter la lecture"
                    onClick={voice.stopReading}
                  />
                ) : (
                  voice.canListen && (
                    <RoundButton
                      icon="mic"
                      label="Poser une autre question à voix haute"
                      onClick={listen}
                    />
                  )
                )}
              </div>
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
        ref={box}
        tabIndex={-1}
        role="dialog"
        aria-label="Assistant"
        onKeyDown={(e) => {
          if (e.key !== "Escape") return;
          if (voice.state === "off") close();
          else voice.cancel();
        }}
        className={`outline-none ${open ? "flex" : "hidden"} fixed inset-x-0 top-0 z-50 h-dvh flex-col bg-white sm:left-auto sm:w-[26rem] sm:border-l sm:border-slate-200 sm:shadow-xl xl:sticky xl:inset-x-auto xl:z-auto xl:shadow-none ${wide ? "xl:w-auto xl:min-w-0 xl:flex-1" : "xl:w-96 xl:shrink-0"} print:hidden`}
      >
        <header className="flex items-center pt-2.5 pr-2.5 pb-1.5 pl-5">
          <h2 className="mr-auto text-base font-semibold text-slate-900">
            Assistant
          </h2>
          {voice.ready && (
            <RoundButton
              icon={voice.muted ? "mute" : "listen"}
              label={voice.muted ? "Remettre la voix" : "Couper la voix"}
              onClick={() => voice.setMuted(!voice.muted)}
            />
          )}
          <RoundButton
            icon="compose"
            label="Nouvelle conversation"
            disabled={busy || !started || voice.state !== "off"}
            onClick={() => {
              voice.stopReading();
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
                  voice.cancel();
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
                aloud={
                  voice.ready
                    ? {
                        reading: voice.reading,
                        onRead: voice.read,
                        onStop: voice.stopReading,
                      }
                    : null
                }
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
          {voice.problem && voice.state === "off" && (
            <div className="px-2 pb-3">
              <Failed message={voice.problem} onRetry={voice.retry} />
            </div>
          )}
          {voice.state === "off" ? (
            <Composer
              value={draft}
              onChange={setDraft}
              onSend={() => void send(draft)}
              onListen={voice.canListen ? listen : null}
              busy={busy || loading}
              field={field}
            />
          ) : (
            <Listening
              state={voice.state}
              seconds={voice.seconds}
              wave={voice.wave}
              onCancel={voice.cancel}
              onSend={voice.send}
            />
          )}
          <p className="mt-2.5 text-center text-xs text-slate-600">
            {voice.state === "off"
              ? "L'assistant prépare des brouillons. Rien n'est envoyé sans vous."
              : "Le son sert à écrire votre question. Pilao ne le garde pas."}
          </p>
        </div>
      </section>
    </>
  );
}
