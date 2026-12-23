"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useMicrophone } from "@/components/assistant/use-microphone";
import { useReader } from "@/components/assistant/use-reader";
import { api, ApiError, errorMessage } from "@/lib/api";
import { canRecord, question, setVoiceMuted, voiceMuted } from "@/lib/voice";

const NOTHING = "Je n'ai rien entendu. Réessayez plus près du micro.";

/**
 * The voice of the window (ADR-071): a question said to the microphone, written down by the
 * server, then given to whoever asked to `listen`; the answers read aloud. The sound of a question stays in the
 * page until it is written down, so that « Réessayer » asks nobody to repeat.
 */
export function useVoice() {
  const [ready, setReady] = useState(false); // switched on in the administration
  const [muted, setMutedState] = useState(false);
  const [writing, setWriting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [kept, setKept] = useState<Blob | null>(null); // to send again
  const leaving = useRef<AbortController | null>(null);
  const heard = useRef<(text: string) => void>(() => undefined);
  const quiet = useRef(false); // `muted`, for an answer that comes later
  const reader = useReader();
  const mic = useMicrophone(() => void send());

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
      leaving.current?.abort();
    };
  }, []);

  /** The tap on the microphone; the words then go to `onHeard`. */
  function listen(onHeard: (text: string) => void) {
    heard.current = onHeard;
    reader.stop();
    reader.unlock();
    setProblem(null);
    setKept(null);
    void mic.start();
  }

  /** The end of the question: it is written down, then asked. */
  async function send() {
    reader.unlock();
    const recorded = await mic.stop();
    if (!recorded) return;
    const mine = new AbortController();
    leaving.current = mine;
    setWriting(true);
    let sound: Blob | null = null;
    try {
      sound = await question(recorded);
    } catch {
      // a sound this browser cannot read back: as if nothing had been said
    }
    if (mine.signal.aborted) return;
    if (sound) await write(sound, mine);
    else fail(NOTHING, null);
  }

  async function write(sound: Blob, mine: AbortController) {
    try {
      const { text } = await api<{ text: string }>("/assistant/listen", {
        body: sound,
        signal: mine.signal,
      });
      if (mine.signal.aborted) return;
      setWriting(false);
      heard.current(text);
    } catch (err) {
      if (mine.signal.aborted) return;
      const again = !(err instanceof ApiError && err.status === 422);
      fail(errorMessage(err), again ? sound : null);
    }
  }

  function fail(message: string, sound: Blob | null) {
    setWriting(false);
    setProblem(message);
    setKept(sound);
  }

  function retry() {
    if (!kept) return;
    const mine = new AbortController();
    leaving.current = mine;
    setProblem(null);
    setWriting(true);
    void write(kept, mine);
  }

  /** The microphone and the question given up: nothing is asked. */
  const { cancel: closeMicrophone } = mic;
  const cancel = useCallback(() => {
    leaving.current?.abort();
    closeMicrophone();
    setWriting(false);
    setProblem(null);
    setKept(null);
  }, [closeMicrophone]);

  function setMuted(next: boolean) {
    if (next) reader.stop();
    quiet.current = next;
    setVoiceMuted(next);
    setMutedState(next);
  }

  /** After a spoken question, unless the voice is turned off or nobody is looking. */
  function answer(id: string) {
    if (!quiet.current && document.visibilityState === "visible")
      void reader.read(id);
  }

  /** « Écouter », under an answer. */
  function read(id: string) {
    reader.unlock();
    setProblem(null);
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
    state: writing ? ("writing" as const) : mic.state,
    seconds: mic.seconds,
    wave: mic.wave,
    problem: problem ?? mic.problem,
    retry: kept ? retry : null,
    listen,
    send: () => void send(),
    cancel,
    reading: reader.reading,
    answer,
    read,
    stopReading: reader.stop,
    muted,
    setMuted,
  };
}

export type Voice = ReturnType<typeof useVoice>;
