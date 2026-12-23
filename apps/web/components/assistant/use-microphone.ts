"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { levels, LONGEST, microphoneProblem } from "@/lib/voice";

const EVERY = 80; // ms between two bars of the wave

type Recording = {
  stream: MediaStream;
  recorder: MediaRecorder;
  parts: Blob[];
  context: AudioContext | null;
  timer: number;
};

/**
 * The microphone, for one question at a time (ADR-071): opened by a tap, closed by the next
 * one, after a minute, or as soon as the page is left. Nothing is ever listened to in between.
 */
export function useMicrophone(onLimit: () => void) {
  const [state, setState] = useState<"off" | "asking" | "on">("off");
  const [seconds, setSeconds] = useState(0);
  const [wave, setWave] = useState<number[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const now = useRef<Recording | null>(null);
  const turn = useRef(0); // a permission given after « Annuler » opens nothing
  const limit = useRef(onLimit);
  useEffect(() => {
    limit.current = onLimit;
  }, [onLimit]);

  /** The red light of the device goes off at once. */
  const release = useCallback(() => {
    const was = now.current;
    now.current = null;
    turn.current += 1;
    if (was) {
      window.clearInterval(was.timer);
      was.stream.getTracks().forEach((track) => track.stop());
      void was.context?.close().catch(() => undefined);
    }
    setState("off");
    return was;
  }, []);

  const cancel = useCallback(() => {
    const was = now.current;
    if (was && was.recorder.state !== "inactive") was.recorder.stop();
    release();
    setProblem(null);
  }, [release]);

  useEffect(() => {
    const leave = () => {
      if (now.current && document.visibilityState === "hidden") cancel();
    };
    document.addEventListener("visibilitychange", leave);
    window.addEventListener("pagehide", cancel);
    return () => {
      document.removeEventListener("visibilitychange", leave);
      window.removeEventListener("pagehide", cancel);
      cancel();
    };
  }, [cancel]);

  async function start() {
    if (now.current || state === "asking") return;
    const mine = ++turn.current;
    setProblem(null);
    setSeconds(0);
    setWave([]);
    setState("asking");
    let context: AudioContext | null = null;
    try {
      context = new AudioContext(); // in the tap itself: iPhone wants it there
    } catch {
      // no wave: the question is recorded all the same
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
      if (turn.current === mine && document.visibilityState === "hidden")
        cancel();
      if (turn.current !== mine) {
        stream.getTracks().forEach((track) => track.stop());
        void context?.close().catch(() => undefined);
        return;
      }
      const recorder = new MediaRecorder(stream);
      const parts: Blob[] = [];
      recorder.ondataavailable = (e) => {
        if (e.data.size) parts.push(e.data);
      };
      recorder.start();
      now.current = {
        stream,
        recorder,
        parts,
        context,
        timer: watch(stream, context),
      };
      setState("on");
    } catch (err) {
      stream?.getTracks().forEach((track) => track.stop());
      void context?.close().catch(() => undefined);
      if (turn.current !== mine) return;
      setState("off");
      setProblem(microphoneProblem(err));
    }
  }

  /** The time and the wave, until the limit. */
  function watch(stream: MediaStream, context: AudioContext | null): number {
    const began = performance.now();
    let read = () => 0;
    if (context) {
      void context.resume().catch(() => undefined);
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      context.createMediaStreamSource(stream).connect(analyser);
      const heard = new Float32Array(analyser.fftSize);
      read = () => {
        analyser.getFloatTimeDomainData(heard);
        const sum = heard.reduce((total, s) => total + s * s, 0);
        return Math.min(1, Math.sqrt(sum / heard.length) * 6);
      };
    }
    let done = false;
    return window.setInterval(() => {
      const past = (performance.now() - began) / 1000;
      const level = read();
      setSeconds(past);
      setWave((before) => levels(before, level));
      if (past >= LONGEST && !done) {
        done = true;
        limit.current();
      }
    }, EVERY);
  }

  /** The question, in the browser's own format; null when nothing was being recorded. */
  async function stop(): Promise<Blob | null> {
    const was = now.current;
    if (!was) return null;
    const { recorder, parts } = was;
    if (recorder.state !== "inactive")
      await new Promise<void>((done) => {
        recorder.onstop = () => done();
        recorder.stop();
      });
    release();
    return new Blob(parts, { type: recorder.mimeType });
  }

  return { state, seconds, wave, problem, start, stop, cancel };
}
