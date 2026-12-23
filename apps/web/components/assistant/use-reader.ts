"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { apiBlob } from "@/lib/api";
import { toWav } from "@/lib/voice";

export type Reading = { id: string; playing: boolean }; // not playing yet: on its way

/**
 * The voice that reads the answers (ADR-071). One sound at a time, always on the same player:
 * a phone only lets a page speak by itself on a player that a tap has already used (`unlock`).
 */
export function useReader() {
  const [reading, setReading] = useState<Reading | null>(null);
  const player = useRef<HTMLAudioElement | null>(null);
  const turn = useRef(0); // a sound that comes after « stop » says nothing
  const last = useRef<{ id: string; sound: Blob } | null>(null); // heard again for free
  const over = useRef<() => void>(() => undefined); // tells whoever waits for the end

  const stop = useCallback(() => {
    turn.current += 1;
    const audio = player.current;
    if (audio?.src) {
      audio.onended = audio.onerror = null;
      audio.pause();
      URL.revokeObjectURL(audio.src);
      audio.removeAttribute("src");
    }
    setReading(null);
    over.current();
  }, []);

  useEffect(() => stop, [stop]);

  /** To be called in the tap itself: a silence, which opens the player. */
  const unlock = useCallback(() => {
    const audio = (player.current ??= new Audio());
    if (audio.src) return;
    const silence = [toWav(new Float32Array(400))];
    audio.src = URL.createObjectURL(new Blob(silence, { type: "audio/wav" }));
    audio.onended = null;
    audio.play().catch(() => undefined);
  }, []);

  async function play(
    id: string,
    mine: number,
    onFailed?: (err: unknown) => void,
  ) {
    const audio = (player.current ??= new Audio());
    try {
      const sound =
        last.current?.id === id
          ? last.current.sound
          : await apiBlob(`/assistant/entries/${id}/speech`, {
              method: "POST",
            });
      last.current = { id, sound };
      if (turn.current !== mine) return;
      audio.src = URL.createObjectURL(sound);
      audio.onended = audio.onerror = stop;
      await audio.play();
      if (turn.current === mine) setReading({ id, playing: true });
    } catch (err) {
      if (turn.current !== mine) return;
      stop();
      onFailed?.(err);
    }
  }

  /** Reads one answer aloud, to its end or until `stop`. When it cannot, it stays written. */
  function read(id: string, onFailed?: (err: unknown) => void): Promise<void> {
    stop();
    setReading({ id, playing: false });
    return new Promise((done) => {
      over.current = done;
      void play(id, turn.current, onFailed);
    });
  }

  return { reading, read, stop, unlock };
}
