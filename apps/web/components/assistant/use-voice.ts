"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useMicrophone } from "@/components/assistant/use-microphone";
import { useReader } from "@/components/assistant/use-reader";
import { api, ApiError, errorMessage } from "@/lib/api";
import {
  liveTalk,
  wayAfter,
  type LiveEnd,
  type LiveState,
  type LiveTalk,
  type LiveTicket,
  type Way,
} from "@/lib/live";
import {
  canRecord,
  canTalk,
  goodbye,
  levels,
  microphoneProblem,
  question,
  setVoiceMuted,
  voiceMuted,
} from "@/lib/voice";

const NOTHING = "Je n'ai rien entendu. Réessayez plus près du micro.";
const AGAIN = "Je n'ai pas bien entendu. Vous pouvez répéter ?";
const OVER =
  "Je n'entends plus rien : j'ai fermé le micro. Touchez-le pour reprendre.";
const LONG = "J'ai fermé le micro après 15 minutes. Touchez-le pour reprendre.";
const CUT =
  "La conversation a été coupée. Touchez le micro pour reprendre, ou écrivez votre question.";
const CLOSED =
  "La conversation ne s'ouvre pas pour le moment. Vous pouvez écrire votre question.";
const SPARE =
  "La conversation en temps réel ne s'est pas ouverte : la voix de secours répond.";
const REST = 5 * 60_000; // ms: after a failure, the other voice answers at once
const ECHO = 250; // ms: the last word leaves the loudspeaker before the microphone opens
const LONGEST_TALK = 15 * 60_000; // ms: a television left on asks no questions all night

export type Phase =
  | "off"
  | "asking" // for the microphone
  | "on" // the person's turn
  | "writing"
  | "thinking"
  | "reading";

/** Asks the assistant; gives the answer to read, or null when none came. */
type Ask = (text: string, live: () => boolean) => Promise<string | null>;

/** The window, for the conversation in real time. */
type View = {
  open: boolean;
  page: string;
  about: string | null; // the passage touched (ADR-106)
  conversation: () => string | null;
  join: (conversation: string) => void;
  heard: (text: string) => void;
  answered: (state: LiveState) => void;
  settle: () => Promise<void>;
};

const clock = () => performance.now();
const since = (at: number) => clock() - at;
const elevenlabs = () => import("@/components/assistant/elevenlabs");
const livekit = () => import("@/components/assistant/livekit");
/** `problem`: why the sound never opened, for the administration's screen. */
const hangUp = ({ id }: LiveTicket, problem?: string) =>
  api(`/assistant/live/${id}/end`, {
    method: "POST",
    keepalive: true,
    ...(problem && { json: { problem: problem.slice(0, 300) } }),
  }).catch(() => undefined); // the server closes it by itself after 3 minutes

/**
 * The spoken conversation of the window. One tap opens it, until the person ends it, says
 * goodbye, says nothing more or leaves the page.
 *
 * In real time (ADR-073) when the administration switched it on: one may speak at any moment,
 * over Pilao's voice too. Otherwise, or when it does not open, turn after turn (ADR-071,
 * ADR-072): each question ends by itself, is written down by the server, asked, its answer read
 * aloud, and the microphone listens again. The sound of a question stays in the page until it is
 * written down, so that « Réessayer » asks nobody to repeat.
 */
export function useVoice(ask: Ask, view: View) {
  const [ready, setReady] = useState(false); // switched on in the administration
  const [realTime, setRealTime] = useState(false); // so is the conversation in real time
  const [byLiveKit, setByLiveKit] = useState(false); // through LiveKit, for now (ADR-094)
  const [live, setLive] = useState(false); // the one going on is in real time
  const [wave, setWave] = useState<number[]>([]);
  const [muted, setMutedState] = useState(false);
  const [phase, setPhase] = useState<Phase>("off");
  const [problem, setProblem] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [kept, setKept] = useState<Blob | null>(null); // to send again
  const talk = useRef<AbortController | null>(null); // the conversation going on
  const asked = useRef(ask);
  const around = useRef(view);
  const line = useRef<{ ticket: LiveTicket; talk: LiveTalk } | null>(null);
  const failedAt = useRef(-REST);
  // what this page asks for once the usual way in was refused: ElevenLabs for a few minutes when
  // it was LiveKit, the plain line for good when it was this network
  const way = useRef<{ asked: Way; at: number } | null>(null);
  const quiet = useRef(false); // `muted`, for an answer that comes later
  const reader = useReader();
  const mic = useMicrophone();

  useEffect(() => {
    // those of the last render: they know the page and the questions
    asked.current = ask;
    around.current = view;
  });

  const { open: shown, page, about } = view;
  useEffect(() => {
    // read again when the window opens, or is come back to: what the administration has just
    // switched on speaks without loading the page again
    let left = false;
    const look = () => {
      if (document.visibilityState === "hidden") return;
      api<{ available: boolean; live: boolean; livekit: boolean }>(
        "/assistant/voice",
      )
        .then((voice) => {
          if (left) return;
          quiet.current = voiceMuted();
          setMutedState(quiet.current);
          setReady(voice.available);
          setRealTime(voice.live);
          setByLiveKit(voice.livekit);
        })
        .catch(() => undefined); // no voice: the window is the written one
    };
    look();
    document.addEventListener("visibilitychange", look);
    return () => {
      left = true;
      document.removeEventListener("visibilitychange", look);
    };
  }, [shown]);

  useEffect(() => () => talk.current?.abort(), []);

  useEffect(() => {
    if (!shown || !realTime) return;
    void elevenlabs().catch(() => undefined);
    if (byLiveKit) void livekit().catch(() => undefined);
  }, [shown, realTime, byLiveKit]);

  useEffect(() => {
    if (!line.current) return;
    api(`/assistant/live/${line.current.ticket.id}/page`, {
      method: "PUT",
      json: { page, about },
    }).catch(() => undefined); // « ce chantier » is asked back
  }, [page, about]);

  const { close: closeMicrophone } = mic;
  const { stop: stopReading } = reader;

  /** The conversation is over: the microphone is given back at once. */
  const end = useCallback(
    (why: { problem?: string; note?: string; sound?: Blob | null } = {}) => {
      talk.current?.abort();
      talk.current = null;
      closeMicrophone();
      setPhase("off");
      setProblem(why.problem ?? null);
      setNote(why.note ?? null);
      setKept(why.sound ?? null);
    },
    [closeMicrophone],
  );

  const cancel = useCallback(() => {
    if (talk.current) stopReading();
    end();
  }, [end, stopReading]);

  useEffect(() => {
    const leave = () => {
      if (talk.current && document.visibilityState === "hidden") cancel();
    };
    document.addEventListener("visibilitychange", leave);
    window.addEventListener("pagehide", cancel);
    return () => {
      document.removeEventListener("visibilitychange", leave);
      window.removeEventListener("pagehide", cancel);
    };
  }, [cancel]);

  /** From the tap on the microphone to the last word; `first`: a question already said;
   * `apart`: files go with the first one, which the real time cannot carry. */
  async function converse(first: Blob | null, apart = false) {
    talk.current?.abort();
    const mine = new AbortController();
    talk.current = mine;
    const still = () => !mine.signal.aborted;
    reader.stop();
    reader.unlock();
    setProblem(null);
    setNote(null);
    setKept(null);
    setPhase("asking");
    const rested = since(failedAt.current) > REST;
    const ticket =
      !first && !apart && realTime && canTalk() && (rested || !ready)
        ? openLive(around.current, wayNow())
        : null;
    try {
      const opened = await mic.open();
      if (!still()) return hangUpLate(ticket);
      if (!opened) {
        hangUpLate(ticket);
        return end();
      }
      stayAwake(mine.signal);
      if (ticket) {
        if (await inRealTime(ticket, mine.signal)) return;
        if (!still()) return;
        if (!ready) return end({ problem: CLOSED });
        if (!(await mic.open())) return still() ? end() : undefined;
      }
      await turns(first, still, mine.signal, apart);
    } catch (err) {
      hangUpLate(ticket);
      if (still()) end({ problem: microphoneProblem(err) });
    }
  }

  function wayNow(): Way | null {
    const { asked, at } = way.current ?? { asked: null, at: 0 };
    return asked === "elevenlabs" && since(at) > REST ? null : asked;
  }

  /** In real time, by the usual way in, then by those that are left (`wayAfter`): the same
   * conversation goes on. False when none works: the voice that takes turns goes on instead. */
  async function inRealTime(
    first: Promise<LiveTicket | null>,
    signal: AbortSignal,
  ): Promise<boolean> {
    let ticket = await first;
    while (ticket) {
      if (signal.aborted) {
        hangUp(ticket);
        return true;
      }
      const next = await oneLine(ticket, signal);
      if (!next) return true;
      if (next === "none") break;
      way.current = { asked: next, at: clock() };
      ticket = await openLive(around.current, next);
    }
    failedAt.current = clock();
    return false;
  }

  /** From the first word to the last. What to try next when the sound did not work. */
  async function oneLine(
    ticket: LiveTicket,
    signal: AbortSignal,
  ): Promise<Way | "none" | null> {
    let heard = false;
    let answered = false;
    around.current.join(ticket.conversation_id);
    const now = liveTalk(
      async (told) =>
        (await (ticket.transport === "room" ? livekit : elevenlabs)()).connect(
          ticket,
          told,
        ),
      () => api<LiveState>(`/assistant/live/${ticket.id}`),
      {
        phase(next) {
          closeMicrophone(); // the conversation has its own
          setLive(true);
          setPhase(next);
        },
        level: (level) =>
          setWave((bars) => levels(bars, Math.min(1, level * 2.5))),
        heard(text) {
          heard = true;
          around.current.heard(text);
        },
        answered(state) {
          answered = true;
          around.current.answered(state);
        },
      },
      signal,
      quiet.current,
    );
    line.current = { ticket, talk: now };
    const why = await now.over;
    line.current = null;
    setLive(false);
    setWave([]);
    const next = wayAfter(ticket.transport, why, heard);
    const told = hangUp(
      ticket,
      next ? `${ticket.transport} : ${now.trouble() || why}` : undefined,
    );
    if (heard) void around.current.settle();
    if (next) {
      if (!signal.aborted) setPhase("asking");
      await told; // a new conversation closes this one: the reason would be lost
      return next;
    }
    if (why !== "left") end(LAST[why] ?? (answered ? OVER_NOW : UNHEARD));
    return null;
  }

  /** The person, then the assistant, and again. Throws when the microphone is lost. */
  async function turns(
    first: Blob | null,
    live: () => boolean,
    signal: AbortSignal,
    apart: boolean,
  ) {
    const began = performance.now();
    let sound = first;
    let answered = false;
    let missed = 0;
    if (realTime && !apart) setNote(SPARE);
    while (live()) {
      if (!sound) {
        setPhase("on");
        const heard = await mic.hear();
        if (!live() || !heard) return;
        if (heard.end === "nobody")
          return end(answered ? { note: OVER } : { problem: NOTHING });
        setPhase("writing");
        // a sound this browser cannot read back: as if nothing had been said
        sound = await question(heard.sound).catch(() => null);
        if (!live()) return;
      }
      setPhase("writing");
      let text: string | null = null;
      if (sound) {
        try {
          text = await written(sound, signal);
        } catch (err) {
          if (live()) end({ problem: errorMessage(err), sound });
          return;
        }
        if (!live()) return;
      }
      sound = null;
      if (text === null) {
        if (++missed === 2) return end({ problem: NOTHING });
        setNote(AGAIN);
        continue;
      }
      missed = 0;
      setNote(null);
      if (goodbye(text)) return end();
      setPhase("thinking");
      const answer = await asked.current(text, live);
      if (!live()) return;
      if (answer === null) return end(); // the window says why
      answered = true;
      if (!quiet.current) {
        setPhase("reading");
        await reader.read(answer);
        await new Promise((done) => setTimeout(done, ECHO));
        if (!live()) return;
      }
      if (performance.now() - began > LONGEST_TALK) return end({ note: LONG });
    }
  }

  function setMuted(next: boolean) {
    if (next) reader.stop();
    line.current?.talk.mute(next);
    quiet.current = next;
    setVoiceMuted(next);
    setMutedState(next);
  }

  /** « Écouter », under an answer: the microphone would hear it. */
  function read(id: string) {
    end();
    reader.unlock();
    void reader.read(id, (err) =>
      setProblem(
        err instanceof ApiError
          ? err.message
          : "Le son n'a pas pu être lu sur cet appareil.",
      ),
    );
  }

  /** Pilao stops talking, and the person has the floor. */
  function interrupt() {
    if (line.current) line.current.talk.hush();
    else reader.stop();
  }

  return {
    ready,
    speaks: ready || realTime,
    byLiveKit,
    realTime, // said before one speaks: ElevenLabs asks for it, and people have a right to know
    canListen: (ready && canRecord()) || (realTime && canTalk()),
    canListenApart: ready && canRecord(), // with files joined
    phase,
    live,
    seconds: live ? 0 : mic.seconds,
    wave: live ? wave : mic.wave,
    problem,
    note,
    retry: kept ? () => void converse(kept) : null,
    start: (apart = false) => void converse(null, apart),
    send: mic.send,
    interrupt,
    cancel,
    reading: reader.reading,
    read,
    stopReading,
    muted,
    setMuted,
  };
}

const OVER_NOW = { note: OVER };
const UNHEARD = { problem: NOTHING };
/** What is said of an end; the others: nobody spoke any more. */
const LAST: Partial<Record<LiveEnd, { problem?: string; note?: string }>> = {
  goodbye: {},
  "hung up": {},
  long: { note: LONG },
  lost: { problem: CUT },
};

/** The way into a conversation in real time, null when it does not open. */
async function openLive(
  { conversation, page, about }: View,
  transport: Way | null,
) {
  try {
    return await api<LiveTicket>("/assistant/live", {
      json: { conversation_id: conversation(), page, about, transport },
    });
  } catch {
    return null; // the administration has the reason; here, the other voice answers
  }
}

function hangUpLate(ticket: Promise<LiveTicket | null> | null) {
  void ticket?.then((late) => late && hangUp(late));
}

/** The words of a sound, null when there were none. */
async function written(sound: Blob, signal: AbortSignal) {
  try {
    const { text } = await api<{ text: string }>("/assistant/listen", {
      body: sound,
      signal,
    });
    return text;
  } catch (err) {
    if (err instanceof ApiError && err.status === 422) return null;
    throw err;
  }
}

/** Nobody touches the screen of a phone while talking: it must not go dark. */
function stayAwake(until: AbortSignal) {
  navigator.wakeLock?.request("screen").then(
    (lock) => {
      const free = () => void lock.release().catch(() => undefined);
      if (until.aborted) free();
      else until.addEventListener("abort", free);
    },
    () => undefined, // refused (battery saver): the conversation goes on
  );
}
