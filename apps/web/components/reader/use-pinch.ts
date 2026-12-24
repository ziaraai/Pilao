"use client";

import { type RefObject, useEffect, useRef } from "react";

const STEP = 0.02; // below 2 %, the movement waits to be worth a drawing

type Origin = { x: number; y: number };

/** Two fingers on a phone, or Ctrl and the wheel: the file grows, not the page around it. */
export function usePinch(
  box: RefObject<HTMLElement | null>,
  onZoom: (factor: number, origin: Origin) => void,
): void {
  const zoom = useRef(onZoom);
  useEffect(() => {
    zoom.current = onZoom;
  });
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    let waiting = 1;
    let apart = 0;
    const grow = (factor: number, origin: Origin) => {
      waiting *= factor;
      if (Math.abs(waiting - 1) < STEP) return;
      zoom.current(waiting, origin);
      waiting = 1;
    };
    const measure = ([a, b]: Touch[]) => ({
      apart: Math.hypot(a!.clientX - b!.clientX, a!.clientY - b!.clientY),
      origin: {
        x: (a!.clientX + b!.clientX) / 2,
        y: (a!.clientY + b!.clientY) / 2,
      },
    });
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const turn = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY;
      const factor = Math.exp(-Math.max(-60, Math.min(60, turn)) / 200);
      grow(factor, { x: e.clientX, y: e.clientY });
    };
    const start = (e: TouchEvent) => {
      if (e.touches.length === 2) apart = measure(Array.from(e.touches)).apart;
    };
    const moved = (e: TouchEvent) => {
      if (e.touches.length !== 2 || apart === 0) return;
      e.preventDefault();
      const now = measure(Array.from(e.touches));
      grow(now.apart / apart, now.origin);
      apart = now.apart;
    };
    const end = () => {
      apart = 0;
      waiting = 1;
    };
    el.addEventListener("wheel", wheel, { passive: false });
    el.addEventListener("touchstart", start, { passive: true });
    el.addEventListener("touchmove", moved, { passive: false });
    el.addEventListener("touchend", end);
    el.addEventListener("touchcancel", end);
    return () => {
      el.removeEventListener("wheel", wheel);
      el.removeEventListener("touchstart", start);
      el.removeEventListener("touchmove", moved);
      el.removeEventListener("touchend", end);
      el.removeEventListener("touchcancel", end);
    };
  }, [box]);
}
