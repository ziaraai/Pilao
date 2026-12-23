"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ending, hears, levels, LONGEST, NOT_YET } from "@/lib/voice";

const EVERY = 80; // ms between two bars of the wave

type Device = {
  stream: MediaStream;
  context: AudioContext | null;
  level: () => number | null; // between 0 and 1; null: this browser cannot tell
};

/** What was heard in one turn, and why it stopped. */
export type Heard = { sound: Blob; end: "said" | "nobody" | "long" | "sent" };

type Take = {
  finish: (end: Heard["end"]) => void;
  giveUp: (lost: boolean) => void;
};

/**
 * The microphone of a conversation (ADR-072): opened by one tap, it listens turn after turn, and
 * tells by itself when the person has finished. Between two turns the page receives no sound;
 * `close` gives the microphone back to the device.
 */
export function useMicrophone() {
  const [seconds, setSeconds] = useState(0);
  const [wave, setWave] = useState<number[]>([]);
  const device = useRef<Device | null>(null);
  const take = useRef<Take | null>(null);
  const opening = useRef(0); // a permission given after the end opens nothing

  const drop = useCallback((lost: boolean) => {
    opening.current += 1;
    take.current?.giveUp(lost);
    if (device.current) release(device.current);
    device.current = null;
  }, []);

  /** The red light of the device goes off at once. */
  const close = useCallback(() => drop(false), [drop]);

  useEffect(() => close, [close]);

  /** In the tap itself. False when it is no longer needed; throws when there is no microphone. */
  const open = useCallback(async (): Promise<boolean> => {
    close();
    const mine = opening.current;
    let context: AudioContext | null = null;
    try {
      context = new AudioContext(); // in the tap itself: iPhone wants it there
    } catch {
      // no wave and no end found by itself: the question is sent by the button
    }
    let stream: MediaStream | null = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      const now = { stream, context, level: meter(stream, context) };
      if (opening.current !== mine || document.visibilityState === "hidden") {
        release(now);
        return false;
      }
      device.current = now;
      for (const track of stream.getAudioTracks()) {
        track.enabled = false; // until it is the person's turn
        track.onended = () => {
          // unplugged, or taken by a call
          if (device.current === now) drop(true);
        };
      }
      return true;
    } catch (err) {
      stream?.getTracks().forEach((track) => track.stop());
      void context?.close().catch(() => undefined);
      if (opening.current === mine) throw err;
      return false;
    }
  }, [close, drop]);

  /** One turn: until the person has finished, or null once closed. Throws when it is lost. */
  const hear = useCallback((): Promise<Heard | null> => {
    const now = device.current;
    if (!now) return Promise.reject(new Error("microphone lost"));
    const tracks = now.stream.getAudioTracks();
    void now.context?.resume().catch(() => undefined); // a phone may have paused it
    setSeconds(0);
    setWave([]);
    return new Promise((done, failed) => {
      const parts: Blob[] = [];
      let timer = 0;
      let recorder: MediaRecorder;
      const stop = () => {
        window.clearInterval(timer);
        take.current = null;
        if (recorder.state !== "inactive") recorder.stop();
        tracks.forEach((track) => (track.enabled = false));
      };
      const giveUp = (lost: boolean) => {
        recorder.onstop = null;
        stop();
        if (lost) failed(new Error("microphone lost"));
        else done(null);
      };
      const finish = (end: Heard["end"]) => {
        recorder.onstop = () =>
          done({ sound: new Blob(parts, { type: recorder.mimeType }), end });
        stop();
      };
      try {
        tracks.forEach((track) => (track.enabled = true));
        recorder = new MediaRecorder(now.stream);
        recorder.ondataavailable = (e) => {
          if (e.data.size) parts.push(e.data);
        };
        recorder.start();
      } catch (err) {
        failed(err);
        return;
      }
      take.current = { finish, giveUp };
      const began = performance.now();
      let before = began;
      let ear = NOT_YET;
      timer = window.setInterval(() => {
        const at = performance.now();
        const level = now.level();
        setSeconds((at - began) / 1000);
        setWave((bars) => levels(bars, Math.min(1, (level ?? 0) * 6)));
        if (level !== null) ear = hears(ear, level, (at - before) / 1000);
        before = at;
        const end = ending(ear) ?? (at - began >= LONGEST * 1000 && "long");
        if (end) finish(end);
      }, EVERY);
    });
  }, []);

  /** The turn ended by hand, in a place too noisy for a silence to be found. */
  const send = useCallback(() => take.current?.finish("sent"), []);

  return { seconds, wave, open, hear, send, close };
}

function release({ stream, context }: Pick<Device, "stream" | "context">) {
  stream.getTracks().forEach((track) => track.stop());
  void context?.close().catch(() => undefined);
}

/** How loud it is right now. */
function meter(stream: MediaStream, context: AudioContext | null) {
  if (!context) return () => null;
  void context.resume().catch(() => undefined);
  const analyser = context.createAnalyser();
  analyser.fftSize = 4096; // about the time between two bars: no word falls in between
  context.createMediaStreamSource(stream).connect(analyser);
  const heard = new Float32Array(analyser.fftSize);
  return () => {
    if (context.state !== "running") return null;
    analyser.getFloatTimeDomainData(heard);
    return Math.sqrt(heard.reduce((sum, s) => sum + s * s, 0) / heard.length);
  };
}
