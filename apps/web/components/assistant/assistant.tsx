"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { DayBrief, Ringing, useReminders } from "@/components/assistant/brief";
import { JoinButton, JoinedFiles } from "@/components/assistant/joined";
import { Kept } from "@/components/assistant/kept";
import {
  Composer,
  Failed,
  RoundButton,
  Said,
  Talking,
  Thinking,
  Welcome,
} from "@/components/assistant/parts";
import { useConversation } from "@/components/assistant/use-conversation";
import { useFiles } from "@/components/assistant/use-files";
import { useVoice } from "@/components/assistant/use-voice";
import { Icon } from "@/components/icon";
import {
  awaitedFile,
  ideas,
  inApp,
  lastSaid,
  type AssistantAnswer,
  type AssistantCard,
  type Turn,
} from "@/lib/assistant";
import { questionWith } from "@/lib/assistant-files";
import { useMe } from "@/lib/auth";
import { credits as creditsText } from "@/lib/credits";
import type { LiveState } from "@/lib/live";
import { announceWritten, onAsked } from "@/lib/written";

/** Room for the page and the conversation side by side (Tailwind's `xl`). */
const beside = () => window.matchMedia("(min-width: 1280px)").matches;

/** What opens the assistant never lies over the page (ADR-104): in the top bar on a phone, in
 * the page's right margin (2rem) on a computer, a bubble once the margin has room for it. */
const IN_TOP_BAR =
  "relative inline-flex h-10 items-center gap-1.5 rounded-full bg-brand-navy px-3.5 text-sm font-semibold text-white hover:bg-[#0a2a63] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-navy lg:hidden";
const IN_MARGIN =
  "relative hidden items-center gap-2 rounded-l-lg bg-brand-navy pt-3 pr-1 pb-3 pl-1 text-[13px] leading-5 font-semibold text-white [writing-mode:vertical-rl] hover:bg-[#0a2a63] focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-white lg:flex min-[104rem]:mr-5 min-[104rem]:h-14 min-[104rem]:rounded-full min-[104rem]:pr-5 min-[104rem]:pl-4 min-[104rem]:text-[15px] min-[104rem]:shadow-[0_6px_20px_rgba(1,24,68,0.24)] min-[104rem]:[writing-mode:horizontal-tb] min-[104rem]:focus-visible:outline-offset-2 min-[104rem]:focus-visible:outline-brand-navy";

/**
 * The assistant (ADR-070): a button on every page, a conversation beside the page. The screen it
 * opens shows on the left while the conversation stays; on a smaller screen the conversation
 * makes room and leaves its answer at the foot of the screen.
 */
export function Assistant({
  userId,
  modules,
  seesPrices,
  wide,
  onWide,
  topBar,
}: {
  userId: string;
  modules: string[];
  seesPrices: boolean;
  wide: boolean;
  onWide: (wide: boolean) => void;
  /** Where its button goes in the top bar of a phone. */
  topBar: HTMLElement | null;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const talk = useConversation(userId, told);
  const { open, setOpen, turns, busy, doing, loading, failed } = talk;
  const [draft, setDraft] = useState("");
  const { me, refresh } = useMe();
  const files = useFiles(); // joined to the question (ADR-085)
  const [over, setOver] = useState(false); // a file held above the window
  const readsQuotes = seesPrices && modules.includes("crm");
  const canJoin = readsQuotes || modules.includes("reponse");
  const price = me.credits?.prices.quote_import ?? 0;
  const [note, setNote] = useState<string | null>(null); // an answer said while closed
  const reminders = useReminders();
  // what is kept (reminders, memory, earlier conversations) shows in place of the conversation
  const [kept, setKept] = useState<{ current: string | null } | null>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const bubble = useRef<HTMLButtonElement>(null);
  const top = useRef<HTMLButtonElement>(null);
  const box = useRef<HTMLElement>(null);
  const now = useRef({ open, pathname });
  const askedFrom = useRef(pathname); // the screen of the last question said in real time
  const left = useRef(pathname); // the screen the last answer left the person on
  const voice = useVoice(say, {
    open,
    page: pathname,
    conversation: talk.conversation,
    join: talk.join,
    heard(text) {
      askedFrom.current = now.current.pathname;
      talk.heard(text);
    },
    answered,
    settle: talk.settle,
  });
  useEffect(() => {
    now.current = { open, pathname };
  }, [open, pathname]);

  const talking = voice.phase !== "off";
  useEffect(() => {
    const dialog = box.current;
    if (!talking || !dialog) return;
    // the bar changes: the keyboard stays in the conversation, « Échap » included
    const stay = () =>
      requestAnimationFrame(() => {
        if (document.activeElement === document.body) dialog.focus();
      });
    stay();
    return () => void stay();
  }, [talking]);

  function show() {
    setNote(null);
    setKept(null);
    setOpen(true);
    // on a phone the keyboard would hide the conversation: it comes at the first touch
    if (beside()) requestAnimationFrame(() => field.current?.focus());
  }

  function close() {
    voice.cancel();
    voice.stopReading();
    left.current = ""; // closed on purpose: no page opens by itself any more
    setOpen(false);
    onWide(false);
    requestAnimationFrame(() => {
      bubble.current?.focus(); // the one shown takes it: a hidden button cannot
      top.current?.focus();
    });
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

  /** `live`: a spoken conversation goes on, even folded above the bubble. */
  function act(
    answer: Pick<AssistantAnswer, "text" | "open" | "changed"> | null,
    from: string,
    live = false,
  ) {
    left.current = from;
    if (!answer) return;
    if (answer.changed) announceWritten(); // the page beside shows it at once
    // closed while it was looking: nothing moves under the person
    if (!now.current.open) setNote(answer.text);
    if (!now.current.open && !live) return;
    const screen = inApp(answer.open);
    if (!screen || now.current.pathname !== from) return;
    left.current = screen.split("?")[0];
    makeRoom(answer.text);
    router.push(screen);
  }

  /** The end of a work started here, told by itself: the pages follow; a file that was waited
   * for opens, if the person stayed where they were. */
  function told(news: Turn[]) {
    announceWritten();
    const words = news.at(-1)?.text ?? null;
    const file = awaitedFile(news);
    const stayed = now.current.pathname === left.current && !busy;
    if (!now.current.open) setNote(words);
    else if (file && stayed) makeRoom(words);
    if (file && stayed) router.push(file);
  }

  async function send(text: string) {
    voice.cancel(); // written after all: nothing more to say about the microphone
    voice.stopReading();
    const joined = await files.deposit();
    if (joined === null) return; // the bar says why, nothing written is lost
    setDraft("");
    const question = questionWith(text, joined.length);
    act(await talk.ask(question, pathname, false, joined), pathname);
    if (joined.length > 0) refresh(); // a quote read is paid
  }

  // « Demander à l'assistant », anywhere in the page
  const asked = useRef<(question: string) => void>(() => {});
  useEffect(() => {
    asked.current = (question) => {
      show();
      void send(question);
    };
  });
  useEffect(() => onAsked((question) => asked.current(question)), []);

  function listen() {
    show();
    voice.start(files.joined.length > 0);
    requestAnimationFrame(() => box.current?.focus()); // « Échap » ends the conversation
  }

  /** A question said aloud, after the words already in the bar; gives the answer to read. */
  async function say(text: string, live: () => boolean) {
    const from = now.current.pathname;
    const joined = await files.deposit();
    if (joined === null) {
      if (!now.current.open) show(); // the bar says why
      return null;
    }
    setDraft("");
    const answer = await talk.ask(`${draft} ${text}`, from, true, joined);
    act(answer, from, live());
    if (joined.length > 0) refresh();
    if (!answer && live() && !now.current.open) show(); // the window says why
    return answer?.id ?? null;
  }

  /** The same, in real time: Pilao has written its answer down, and is about to say it. */
  function answered({ entries, answer, problem, pending }: LiveState) {
    talk.written(entries, problem, pending);
    const said = entries.findLast((entry) => entry.id === answer?.id);
    if (answer && said)
      act({ ...answer, text: said.text }, askedFrom.current, true);
    else if (!now.current.open) setNote(problem);
  }

  function removed(card: AssistantCard, list: string) {
    talk.removed(card);
    if (pathname === card.href) router.replace(list);
  }

  function take(added: File[]) {
    files.add(added);
    field.current?.focus();
  }

  const waiting = reminders.due.length > 0; // a reminder whose time has come
  const label = waiting
    ? "Ouvrir l'assistant : un rappel attend"
    : "Ouvrir l'assistant";
  const mark = waiting && (
    <span
      aria-hidden
      className="absolute -top-0.5 -left-0.5 h-4 w-4 rounded-full border-2 border-white bg-red-600"
    />
  );
  const started = turns.length > 0;
  const count = files.joined.length;
  // files go with a question said aloud too, in the voice that takes turns
  const canTell = count > 0 ? voice.canListenApart : voice.canListen;
  const joined = (
    <JoinedFiles
      joined={files.joined}
      sending={files.sending}
      hint={
        readsQuotes && price > 0
          ? `Lire un devis : ${creditsText(price)}. Ranger un autre fichier est gratuit.`
          : null
      }
      problem={files.problem}
      onRemove={files.remove}
    />
  );
  return (
    <>
      {!open &&
        topBar &&
        createPortal(
          <button
            ref={top}
            type="button"
            aria-label={label}
            onClick={show}
            className={IN_TOP_BAR}
          >
            <Icon name="assistant" className="h-5 w-5" />
            Assistant
            {mark}
          </button>,
          topBar,
        )}
      {!open && (
        <div className="fixed right-0 bottom-4 z-30 flex flex-col items-end gap-2 sm:bottom-5 print:hidden">
          {note && (
            <div className="mr-4 w-[min(22rem,calc(100vw-2rem))] rounded-2xl border border-slate-200 bg-white p-1.5 shadow-lg">
              <div className="flex items-start gap-1 pl-2.5">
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
                {!talking && (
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
                          label="Parler à Pilao"
                          onClick={() => voice.start()}
                        />
                      )
                    )}
                  </div>
                )}
              </div>
              {voice.phase !== "off" ? (
                <div className="p-1 pt-1.5">
                  <Talking
                    phase={voice.phase}
                    doing={doing}
                    seconds={voice.seconds}
                    wave={voice.wave}
                    onEnd={voice.cancel}
                    onSend={voice.live ? null : voice.send}
                    onInterrupt={voice.interrupt}
                  />
                </div>
              ) : (
                (voice.problem ?? voice.note) && (
                  <p
                    role="status"
                    className="px-2.5 pb-2 text-sm text-slate-600"
                  >
                    {voice.problem ?? voice.note}
                  </p>
                )
              )}
            </div>
          )}
          {!note && !talking && reminders.toShow.length > 0 && (
            <div className="mr-4">
              <Ringing
                reminders={reminders.toShow}
                onDone={reminders.reload}
                onClose={reminders.close}
              />
            </div>
          )}
          <button
            ref={bubble}
            type="button"
            aria-label={label}
            onClick={show}
            className={IN_MARGIN}
          >
            <Icon
              name="assistant"
              className="h-5 w-5 min-[104rem]:h-6 min-[104rem]:w-6"
            />
            Assistant
            {mark}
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
          if (talking) voice.cancel();
          else close();
        }}
        onPaste={(e) => {
          const pasted = Array.from(e.clipboardData.files);
          if (!canJoin || pasted.length === 0) return;
          e.preventDefault();
          take(pasted);
        }}
        onDragOver={(e) => {
          if (!canJoin || !e.dataTransfer.types.includes("Files")) return;
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node | null))
            setOver(false);
        }}
        onDrop={(e) => {
          if (!canJoin || !e.dataTransfer.types.includes("Files")) return;
          e.preventDefault();
          setOver(false);
          take(Array.from(e.dataTransfer.files));
        }}
        className={`outline-none ${open ? "flex" : "hidden"} fixed inset-x-0 top-0 z-50 h-dvh flex-col bg-white sm:left-auto sm:w-[26rem] sm:border-l sm:border-slate-200 sm:shadow-xl xl:sticky xl:inset-x-auto xl:z-auto xl:shadow-none ${wide ? "xl:w-auto xl:min-w-0 xl:flex-1" : "xl:w-96 xl:shrink-0"} print:hidden`}
      >
        {over && (
          <p className="pointer-events-none absolute inset-3 z-10 grid place-items-center rounded-3xl border-2 border-dashed border-brand-navy bg-white/95 text-base font-semibold text-brand-navy">
            Déposez le fichier ici
          </p>
        )}
        <header
          className={`flex items-center pt-2.5 pr-2.5 pb-1.5 ${kept ? "pl-2.5" : "pl-5"}`}
        >
          {kept && (
            <RoundButton
              icon="back"
              label="Revenir à la conversation"
              onClick={() => setKept(null)}
            />
          )}
          <h2 className="mr-auto text-base font-semibold text-slate-900">
            {kept ? "Rappels et historique" : "Assistant"}
          </h2>
          {voice.speaks && !kept && (
            <RoundButton
              icon={voice.muted ? "mute" : "listen"}
              label={voice.muted ? "Remettre la voix" : "Couper la voix"}
              onClick={() => voice.setMuted(!voice.muted)}
            />
          )}
          {!kept && (
            <span className="relative">
              <RoundButton
                icon="history"
                label="Rappels et anciennes conversations"
                disabled={busy || talking}
                onClick={() => setKept({ current: talk.conversation() })}
              />
              {waiting && (
                <span
                  aria-hidden
                  className="pointer-events-none absolute top-2 right-2 h-2.5 w-2.5 rounded-full border-2 border-white bg-red-600 box-content"
                />
              )}
            </span>
          )}
          <RoundButton
            icon="compose"
            label="Nouvelle conversation"
            disabled={busy || (!started && !kept) || talking}
            onClick={() => {
              voice.stopReading();
              setKept(null);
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
        {kept ? (
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
            <div className="mx-auto w-full max-w-3xl px-5 pt-3 pb-8">
              <Kept
                current={kept.current}
                onTalk={(id) => {
                  setKept(null);
                  voice.stopReading();
                  if (id !== kept.current) void talk.resume(id);
                }}
                onGone={(id) => {
                  if (id !== kept.current) return;
                  talk.restart();
                  setKept({ current: null });
                }}
                onReminders={reminders.reload}
              />
            </div>
          </div>
        ) : (
          <>
            {/* column-reverse keeps the last words in sight as the conversation grows; « Le point du
                jour » is read from its top */}
            <div
              className={`flex min-h-0 flex-1 overflow-y-auto overscroll-contain ${started ? "flex-col-reverse" : "flex-col"}`}
            >
              <div
                role="log"
                aria-label="Conversation"
                className="@container mx-auto flex min-h-full w-full max-w-3xl shrink-0 flex-col gap-5 px-5 pt-3 pb-6"
              >
                {!started && !loading && !failed && (
                  <Welcome
                    brief={
                      open && (
                        <DayBrief
                          onOpen={() => makeRoom(null)}
                          onDone={reminders.reload}
                        />
                      )
                    }
                    ideas={ideas(modules, seesPrices, pathname)}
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
                {(busy || (voice.live && voice.phase === "thinking")) && (
                  <Thinking doing={doing} />
                )}
                {failed && !busy && (
                  <Failed
                    message={failed}
                    onRetry={
                      lastSaid(turns)?.kind === "user" && !voice.live
                        ? async () => act(await talk.retry(pathname), pathname)
                        : null
                    }
                  />
                )}
              </div>
            </div>
            <div className="mx-auto w-full max-w-3xl px-4 pb-4">
              {voice.problem && !talking && (
                <div className="px-2 pb-3">
                  <Failed message={voice.problem} onRetry={voice.retry} />
                </div>
              )}
              {voice.phase === "off" ? (
                <Composer
                  value={draft}
                  onChange={setDraft}
                  onSend={() => void send(draft)}
                  onListen={canTell ? listen : null}
                  busy={busy || loading || files.sending}
                  field={field}
                  join={
                    canJoin && (
                      <JoinButton
                        onFiles={take}
                        disabled={busy || loading || files.sending}
                      />
                    )
                  }
                  joined={joined}
                  count={count}
                />
              ) : (
                <Talking
                  phase={voice.phase}
                  doing={doing}
                  seconds={voice.seconds}
                  wave={voice.wave}
                  onEnd={voice.cancel}
                  onSend={voice.live ? null : voice.send}
                  onInterrupt={voice.interrupt}
                  joined={joined}
                />
              )}
              <p
                role="status"
                className="mt-2.5 text-center text-xs text-balance text-slate-600"
              >
                {voice.note ??
                  (talking
                    ? voice.live
                      ? `En temps réel. Parlez quand vous voulez, même pendant sa réponse.${voice.byLiveKit ? "" : " Le son n'est pas gardé."}`
                      : `${voice.realTime ? "Voix de secours, chacun son tour. " : ""}Parlez : Pilao répond tout seul. Le son n'est pas gardé.`
                    : "L'assistant fait ce que vous demandez. Rien n'est envoyé ni supprimé sans votre « oui »." +
                      (voice.realTime && voice.canListen
                        ? ` À la voix, c'est une IA : le son passe par ${voice.byLiveKit ? "LiveKit et ElevenLabs, qui peut garder ce qui est dit" : "ElevenLabs, sans être gardé"}.`
                        : ""))}
              </p>
            </div>
          </>
        )}
      </section>
    </>
  );
}
