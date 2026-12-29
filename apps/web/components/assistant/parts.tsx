"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";

import { Icon, type IconName } from "@/components/icon";
import type { Reading } from "@/components/assistant/use-reader";
import type { Phase } from "@/components/assistant/use-voice";
import { SendLink } from "@/components/crm/send-link";
import { Spinner } from "@/components/ui";
import { ApiError, api, apiDone, errorMessage } from "@/lib/api";
import {
  doingWords,
  inApp,
  kindIcon,
  outside,
  removal,
  shared,
  type AssistantCard,
  type Doing,
  type Idea,
  type Turn,
} from "@/lib/assistant";
import { plain } from "@/lib/chapters";
import { type Desk, elsewhere } from "@/lib/desk";
import { unbroken } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import { BARS, clock, LONGEST } from "@/lib/voice";
import { announceWritten } from "@/lib/written";

const PILL =
  "inline-flex min-h-10 items-center justify-center gap-2 rounded-full px-4 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-navy disabled:opacity-50";
const PILL_MAIN = `${PILL} bg-brand-navy text-white hover:bg-[#0a2a63]`;
const PILL_PLAIN = `${PILL} border border-slate-200 bg-white text-slate-900 hover:bg-slate-50`;

export function RoundButton({
  icon,
  label,
  onClick,
  disabled,
  className = "",
}: {
  icon: IconName;
  label: string;
  onClick: () => void;
  disabled?: boolean;
  className?: string;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      disabled={disabled}
      className={`grid h-11 w-11 shrink-0 place-items-center rounded-full text-slate-900 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-brand-navy disabled:opacity-40 ${className}`}
    >
      <Icon name={icon} />
    </button>
  );
}

// ---------- a conversation not started ---------------------------------------------------------

export function Welcome({
  ideas,
  onPick,
  brief,
}: {
  ideas: Idea[];
  onPick: (idea: Idea) => void;
  brief: ReactNode; // « Le point du jour »
}) {
  return (
    <div className="flex flex-1 flex-col justify-center gap-6 py-6">
      <h2 className="text-center text-2xl font-semibold text-slate-900">
        Que puis-je faire pour vous ?
      </h2>
      {brief}
      <div className="grid gap-2 @xl:grid-cols-2">
        {ideas.map((idea) => (
          <button
            key={idea.label}
            type="button"
            onClick={() => onPick(idea)}
            className="min-h-13 rounded-2xl border border-slate-200 px-4 py-2.5 text-left text-[15px] text-slate-600 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-brand-navy"
          >
            <strong className="font-semibold text-slate-900">
              {idea.label}
            </strong>{" "}
            {idea.detail}
          </button>
        ))}
      </div>
    </div>
  );
}

// ---------- what was said ------------------------------------------------------------------------

export function Said({
  turn,
  onOpen,
  onRemoved,
  aloud,
  desk = null,
}: {
  turn: Turn;
  onOpen: () => void;
  onRemoved: (card: AssistantCard, list: string) => void;
  aloud: Aloud | null;
  /** What is open beside: the answers do not show the way to it. */
  desk?: Desk | null;
}) {
  if (turn.kind === "user")
    return (
      <div className="ml-14 flex flex-col items-end gap-1.5 self-end">
        {turn.cards.map((card) => (
          <Link
            key={card.id}
            href={inApp(card.href) ?? "/accueil"}
            onClick={onOpen}
            className="flex min-h-10 max-w-full items-center gap-2 rounded-2xl border border-slate-200 px-3 text-sm text-slate-900 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-brand-navy"
          >
            <Icon
              name={kindIcon(card.kind)}
              className="h-5 w-5 text-slate-500"
            />
            <span className="truncate">{card.title}</span>
          </Link>
        ))}
        {turn.about && (
          <p className="line-clamp-2 border-r-2 border-slate-300 pr-2.5 text-right text-sm text-slate-600">
            « {plain(turn.about)} »
          </p>
        )}
        <p className="rounded-3xl bg-slate-100 px-4 py-2.5 text-[15px] whitespace-pre-line text-slate-900 [overflow-wrap:anywhere]">
          {turn.text}
        </p>
      </div>
    );
  const drafts = turn.cards.filter((c) => removal(c));
  const shares = turn.cards.filter((c) => shared(c));
  const records = turn.cards.filter(
    (c) => !removal(c) && !shared(c) && elsewhere(c.href, desk),
  );
  const screen = inApp(turn.open ?? null);
  const follow = screen && elsewhere(screen, desk) ? screen : null; // what it told by itself: seen in one touch
  return (
    <div className="space-y-2">
      <p className="text-[15px] leading-relaxed whitespace-pre-line text-slate-900 [overflow-wrap:anywhere]">
        {unbroken(turn.text)}
      </p>
      {drafts.map((card) => (
        <Draft
          key={card.id}
          card={card}
          onOpen={onOpen}
          onRemoved={onRemoved}
        />
      ))}
      {shares.map((card) => (
        <Share key={`${card.kind}-${card.id}`} card={card} onOpen={onOpen} />
      ))}
      {records.length > 0 && (
        <ul className="overflow-hidden rounded-2xl border border-slate-200">
          {records.map((card) => (
            <li
              key={`${card.kind}-${card.id}`}
              className="border-b border-slate-200 last:border-b-0"
            >
              <Record card={card} onOpen={onOpen} />
            </li>
          ))}
        </ul>
      )}
      {follow && (
        <Link href={follow} onClick={onOpen} className={PILL_PLAIN}>
          Ouvrir
        </Link>
      )}
      <div className="-ml-2 flex">
        {aloud && turn.id && <Listen id={turn.id} aloud={aloud} />}
        <Copy text={turn.text} />
      </div>
    </div>
  );
}

/** The answers can be heard: which one is being read, and how to start or stop. */
export type Aloud = {
  reading: Reading | null;
  onRead: (id: string) => void;
  onStop: () => void;
};

const SMALL =
  "grid h-9 w-9 place-items-center rounded-full hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-brand-navy";

function Listen({ id, aloud }: { id: string; aloud: Aloud }) {
  const reading = aloud.reading?.id === id ? aloud.reading : null;
  const label = reading ? "Arrêter la lecture" : "Écouter la réponse";
  return (
    <button
      type="button"
      aria-label={label}
      title={reading ? "Arrêter" : "Écouter"}
      onClick={() => (reading ? aloud.onStop() : aloud.onRead(id))}
      className={`${SMALL} ${reading ? "text-brand-navy" : "text-slate-500"}`}
    >
      {reading && !reading.playing ? (
        <Spinner />
      ) : (
        <Icon
          name={reading ? "stop" : "listen"}
          className="h-[18px] w-[18px]"
        />
      )}
    </button>
  );
}

function Copy({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  useEffect(() => {
    if (!done) return;
    const timer = setTimeout(() => setDone(false), 2000);
    return () => clearTimeout(timer);
  }, [done]);
  return (
    <button
      type="button"
      aria-label={done ? "Réponse copiée" : "Copier la réponse"}
      title={done ? "Copié" : "Copier"}
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(
          () => setDone(true),
          () => undefined, // refused by the browser: the text can still be selected
        );
      }}
      className={`${SMALL} text-slate-500`}
    >
      <Icon name={done ? "check" : "copy"} className="h-[18px] w-[18px]" />
    </button>
  );
}

const RECORD =
  "flex items-center gap-3 px-3.5 py-2.5 hover:bg-slate-50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-navy";

/** A record of Pilao, or a page found on the Internet: that one opens in another tab. */
function Record({ card, onOpen }: { card: AssistantCard; onOpen: () => void }) {
  const page = outside(card.href);
  const shown = (
    <>
      <Icon name={kindIcon(card.kind)} className="h-5 w-5 text-slate-500" />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-semibold text-slate-900">
          {card.title}
        </span>
        <span className="block truncate text-[13px] text-slate-600">
          {card.detail}
        </span>
      </span>
      <Icon
        name={page ? "external" : "chevron"}
        className="h-4 w-4 text-slate-400"
      />
    </>
  );
  return page ? (
    <a href={page} target="_blank" rel="noopener noreferrer" className={RECORD}>
      {shown}
      <span className="sr-only">(nouvel onglet)</span>
    </a>
  ) : (
    <Link
      href={inApp(card.href) ?? "/accueil"}
      onClick={onOpen}
      className={RECORD}
    >
      {shown}
    </Link>
  );
}

/** A quote for the client by SMS or WhatsApp: its address is made when the person asks for it
 * here, and the message leaves from their own phone. */
type Made = { url: string; phone?: string | null };

function Share({ card, onOpen }: { card: AssistantCard; onOpen: () => void }) {
  const [made, setMade] = useState<Made | null>(null);
  const making = useAction();
  const share = shared(card);
  if (!share) return null;

  async function make(path: string) {
    const link = await making.run(() => api<Made>(path, { method: "POST" }));
    if (!link) return;
    setMade(link);
    announceWritten(); // the quote open beside is now « Envoyé »
  }

  return (
    <div className="space-y-3 rounded-2xl border border-slate-200 p-4">
      <p className="text-[15px] font-semibold text-slate-900">{card.title}</p>
      {making.error && (
        <p role="alert" className="text-sm text-red-700">
          {making.error}
        </p>
      )}
      {made ? (
        <SendLink
          url={made.url}
          message={share.message(made.url)}
          phone={made.phone}
        />
      ) : (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => make(share.path)}
            disabled={making.busy}
            className={PILL_MAIN}
          >
            {making.busy && <Spinner />}
            {share.send}
          </button>
          <Link
            href={inApp(card.href) ?? "/crm"}
            onClick={onOpen}
            className={PILL_PLAIN}
          >
            {share.see}
          </Link>
        </div>
      )}
    </div>
  );
}

/** A quote, an invoice or an order the assistant wrote. Sending or issuing it stays on its own page. */
function Draft({
  card,
  onOpen,
  onRemoved,
}: {
  card: AssistantCard;
  onOpen: () => void;
  onRemoved: (card: AssistantCard, list: string) => void;
}) {
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function remove() {
    const where = removal(card);
    if (!where) return;
    setBusy(true);
    setError(null);
    try {
      await apiDone(where.path, { method: "DELETE" });
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 404)) {
        setError(errorMessage(err));
        setBusy(false);
        return;
      } // already gone
    }
    onRemoved(card, where.list);
  }

  return (
    <div className="space-y-3 rounded-2xl border border-slate-200 p-4">
      <div>
        <p className="text-[15px] font-semibold text-slate-900">{card.title}</p>
        <p className="text-sm text-slate-600">{card.detail}</p>
      </div>
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      {sure ? (
        <div className="flex flex-wrap items-center gap-2">
          <p className="w-full text-sm text-slate-900">
            Supprimer ce brouillon ?
          </p>
          <button
            type="button"
            onClick={remove}
            disabled={busy}
            className={`${PILL} border border-red-300 bg-white text-red-700 hover:bg-red-50`}
          >
            {busy && <Spinner />}
            Oui, supprimer
          </button>
          <button
            type="button"
            onClick={() => setSure(false)}
            disabled={busy}
            className={PILL_PLAIN}
          >
            Garder
          </button>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Link
            href={inApp(card.href) ?? "/accueil"}
            onClick={onOpen}
            className={PILL_MAIN}
          >
            Relire
          </Link>
          <button
            type="button"
            onClick={() => setSure(true)}
            className={PILL_PLAIN}
          >
            Supprimer
          </button>
        </div>
      )}
    </div>
  );
}

export function Thinking({ doing }: { doing: Doing | null }) {
  return (
    <p
      role="status"
      className="flex items-center gap-2.5 text-[15px] text-slate-600"
    >
      <span
        aria-hidden="true"
        className="h-3 w-3 rounded-full bg-brand-navy motion-safe:animate-pulse"
      />
      {doingWords(doing)}
    </p>
  );
}

export function Failed({
  message,
  onRetry,
}: {
  message: string;
  onRetry: (() => void) | null;
}) {
  return (
    <div role="alert" className="space-y-2">
      <p className="text-[15px] text-red-700">{message}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className={PILL_PLAIN}>
          Réessayer
        </button>
      )}
    </div>
  );
}

// ---------- the bar --------------------------------------------------------------------------------

const BAR =
  "rounded-[28px] border border-slate-200 bg-white shadow-[0_2px_12px_rgba(15,23,42,0.07)] focus-within:border-slate-400";
const ROW = "flex items-end gap-1 py-1.5 pr-1.5";
const GO =
  "grid h-11 w-11 shrink-0 place-items-center rounded-full bg-brand-navy text-white hover:bg-[#0a2a63] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-navy disabled:bg-slate-200 disabled:text-slate-500";

const WORDS: Record<Exclude<Phase, "off" | "thinking">, string> = {
  asking: "J'ouvre le micro…",
  on: "Je vous écoute",
  writing: "J'écris votre question…",
  reading: "Je vous réponds…",
};

/** The bar of a spoken conversation: whose turn it is. Nothing to press between two questions. */
export function Talking({
  phase,
  seconds,
  wave,
  onEnd,
  onSend,
  onInterrupt,
  joined,
  doing = null,
}: {
  phase: Exclude<Phase, "off">;
  seconds: number;
  wave: number[];
  onEnd: () => void;
  onSend: (() => void) | null; // null: in real time there is nothing to send
  onInterrupt: () => void;
  joined?: React.ReactNode; // the files that go with what is said
  doing?: Doing | null;
}) {
  const words = phase === "thinking" ? doingWords(doing) : WORDS[phase];
  const reading = phase === "reading";
  return (
    <div className={BAR}>
      {joined}
      <div className={`${ROW} pl-1.5`}>
        <RoundButton
          icon="close"
          label="Terminer la conversation"
          onClick={onEnd}
        />
        <p role="status" className="sr-only">
          {phase === "on" ? words : ""}
        </p>
        <div
          aria-hidden="true"
          className="flex h-11 min-w-0 flex-1 items-center gap-3 px-1 text-[15px] text-slate-600"
        >
          {phase === "on" ? (
            <>
              <span className="shrink-0">{words}</span>
              <span className="flex h-7 min-w-0 flex-1 items-center justify-end gap-[3px] overflow-hidden">
                {(wave.length ? wave : Array<number>(BARS).fill(0)).map(
                  (level, i) => (
                    <span
                      key={i}
                      className="w-[3px] shrink-0 rounded-full bg-brand-navy"
                      style={{ height: `${Math.max(12, level * 100)}%` }}
                    />
                  ),
                )}
              </span>
              {seconds > LONGEST - 10 && (
                <span className="font-semibold text-amber-800 tabular-nums">
                  {clock(seconds)}
                </span>
              )}
            </>
          ) : (
            <>
              <span className="h-3 w-3 shrink-0 rounded-full bg-brand-navy motion-safe:animate-pulse" />
              {words}
            </>
          )}
        </div>
        {(reading || onSend) && (
          <button
            type="button"
            aria-label={reading ? "Interrompre Pilao" : "Envoyer tout de suite"}
            title={reading ? "Interrompre" : "Envoyer tout de suite"}
            disabled={!reading && phase !== "on"}
            onClick={reading ? onInterrupt : (onSend ?? undefined)}
            className={GO}
          >
            <Icon name={reading ? "stop" : "send"} />
          </button>
        )}
      </div>
    </div>
  );
}

export function Composer({
  value,
  onChange,
  onSend,
  onListen,
  busy,
  field,
  placeholder = "Demandez à Pilao",
  join = null,
  joined = null,
  count = 0,
}: {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onListen: (() => void) | null; // null: no voice here
  busy: boolean;
  field: React.RefObject<HTMLTextAreaElement | null>;
  placeholder?: string;
  join?: React.ReactNode; // « + »
  joined?: React.ReactNode; // what is joined, above the question
  count?: number; // files joined: they may go without a word
}) {
  const ready = !busy && (value.trim() !== "" || count > 0);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (ready) onSend();
      }}
      className={BAR}
    >
      {joined}
      <div className={`${ROW} ${join ? "pl-1.5" : "pl-5"}`}>
        {join}
        {/* the copy under the field gives it its height as it is written, up to the limit */}
        <div className="grid max-h-40 min-w-0 flex-1 overflow-y-auto">
          <span
            aria-hidden="true"
            className="invisible py-2.5 text-base leading-6 whitespace-pre-wrap [grid-area:1/1] [overflow-wrap:anywhere]"
          >
            {`${value} `}
          </span>
          <textarea
            ref={field}
            rows={1}
            value={value}
            maxLength={2000}
            aria-label="Votre demande"
            placeholder={placeholder}
            enterKeyHint="send"
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing)
                return;
              e.preventDefault();
              if (ready) onSend();
            }}
            className="w-full resize-none overflow-hidden bg-transparent py-2.5 [grid-area:1/1] text-base leading-6 text-slate-900 outline-none placeholder:text-slate-500"
          />
        </div>
        {onListen && (
          <RoundButton
            icon="mic"
            label="Parler à Pilao"
            onClick={onListen}
            disabled={busy}
          />
        )}
        <button
          type="submit"
          aria-label="Envoyer"
          disabled={!ready}
          className={GO}
        >
          <Icon name="send" />
        </button>
      </div>
    </form>
  );
}
