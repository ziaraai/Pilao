"use client";

import type { PointerEvent } from "react";

import {
  FRAME,
  type Stroke,
  pathOf,
  pointIn,
  withPoint,
} from "@/lib/quote-page";

/** Where the client signs, with a finger or the mouse: lines, not a picture, so that the
 * signature is as sharp on the PDF as here. */
export function SignaturePad({
  strokes,
  onChange,
  disabled,
}: {
  strokes: Stroke[];
  onChange: (next: (before: Stroke[]) => Stroke[]) => void;
  disabled?: boolean;
}) {
  function draw(e: PointerEvent<SVGSVGElement>, starts: boolean) {
    if (disabled || !e.isPrimary) return; // a second finger or the palm is not the signature
    const box = e.currentTarget.getBoundingClientRect();
    const seen = starts ? [] : (e.nativeEvent.getCoalescedEvents?.() ?? []);
    const points = (seen.length ? seen : [e.nativeEvent]).map((p) =>
      pointIn(box, p.clientX, p.clientY),
    );
    onChange((before) =>
      points.reduce((all, point) => withPoint(all, point, starts), before),
    );
  }

  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <span id="signature-label" className="text-sm font-medium">
          Votre signature
        </span>
        <button
          type="button"
          className="min-h-11 px-2 text-sm font-semibold text-brand-navy underline disabled:opacity-40"
          disabled={disabled || !strokes.length}
          onClick={() => onChange(() => [])}
        >
          Effacer
        </button>
      </div>
      <div className="relative">
        <svg
          role="img"
          aria-labelledby="signature-label"
          data-signature
          viewBox={`0 0 ${FRAME.width} ${FRAME.height}`}
          className="block aspect-[2/1] w-full cursor-crosshair touch-none select-none rounded-lg border-2 border-dashed border-slate-400 bg-white"
          onPointerDown={(e) => {
            e.currentTarget.setPointerCapture(e.pointerId);
            draw(e, true);
          }}
          onPointerMove={(e) => {
            if (e.currentTarget.hasPointerCapture(e.pointerId)) draw(e, false);
          }}
        >
          <line
            x1="16"
            x2="184"
            y1="78"
            y2="78"
            className="stroke-slate-300"
            strokeWidth="0.6"
          />
          {strokes.map((stroke, i) => (
            <path
              key={i}
              d={pathOf(stroke)}
              fill="none"
              stroke="var(--brand-navy)"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          ))}
        </svg>
        {!strokes.length && (
          <span className="pointer-events-none absolute inset-0 flex items-center justify-center text-slate-500">
            Signez ici avec votre doigt
          </span>
        )}
      </div>
    </div>
  );
}
