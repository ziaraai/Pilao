"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useMicrophone } from "@/components/assistant/use-microphone";
import { useReader } from "@/components/assistant/use-reader";
import { api, ApiError, errorMessage } from "@/lib/api";
import {
  canRecord,
  goodbye,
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

/**
 * The spoken conversation of the window (ADR-071, ADR-072). One tap opens it; then each question
 * ends by itself, is written down by the server, asked, its answer read aloud, and the
 * microphone listens again, until the person ends it, says goodbye, says nothing more or leaves
 * the page. The sound of a question stays in the page until it is written down, so that
 * « Réessayer » asks nobody to repeat.
 */
export function useVoice(ask: Ask) {
  const [ready, setReady] = useState(false); // switched on in the administration
  const [muted, setMutedState] = useState(false);
  const [phase, setPhase] = useState<Phase>("off");
  const [problem, setProblem] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [kept, setKept] = useState<Blob | null>(null); // to send again
  const talk = useRef<AbortController | null>(null); // the conversation going on
  const asked = useRef(ask);
  const quiet = useRef(false); // `muted`, for an answer that comes later
  const reader = useReader();
  const mic = useMicrophone();

  useEffect(() => {
    asked.current = ask; // the one of the last render: it knows the page and the questions
  });

  useEffect(() => {
    let left = false;
    api<{ available: boolean }>("/assistant/voice")
      .then((voice) => {
        if (left) return;
        quiet.current = voiceMuted();
        setMutedState(quiet.current);
        setReady(voice.available);
      })
      .catch(() => undefined); // no voice: the window is the written one
    return () => {
      left = true;
      talk.current?.abort();
    };
  }, []);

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

  /** From the tap on the microphone to the last word; `first`: a question already said. */
  async function converse(first: Blob | null) {
    talk.current?.abort();
    const mine = new AbortController();
    talk.current = mine;
    const live = () => !mine.signal.aborted;
    reader.stop();
    reader.unlock();
    setProblem(null);
    setNote(null);
    setKept(null);
    setPhase("asking");
    try {
      if (await mic.open()) {
        stayAwake(mine.signal);
        await turns(first, live, mine.signal);
      } else if (live()) end();
    } catch (err) {
      if (live()) end({ problem: microphoneProblem(err) });
    }
  }

  /** The person, then the assistant, and again. Throws when the microphone is lost. */
  async function turns(
    first: Blob | null,
    live: () => boolean,
    signal: AbortSignal,
  ) {
    const began = performance.now();
    let sound = first;
    let answered = false;
    let missed = 0;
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

  return {
    ready,
    canListen: ready && canRecord(),
    phase,
    seconds: mic.seconds,
    wave: mic.wave,
    problem,
    note,
    retry: kept ? () => void converse(kept) : null,
    start: () => void converse(null),
    send: mic.send,
    cancel,
    reading: reader.reading,
    read,
    stopReading,
    muted,
    setMuted,
  };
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
