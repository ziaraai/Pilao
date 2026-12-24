"use client";

import { useLayoutEffect, useRef, useState } from "react";

import {
  Bar,
  BarButton,
  BarLine,
  FullButton,
  ReaderFrame,
  Zoom,
} from "@/components/reader/bar";
import { usePinch } from "@/components/reader/use-pinch";

const STEPS = [0.1, 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4];
const FITS = [
  { value: "whole", label: "Entière" },
  { value: "width", label: "Largeur" },
];
const EDGE = 24; // px around the picture

/** A picture: a photo of a quote, a scanned attestation. */
export function ImageReader({ url, name }: { url: string; name: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<{ width: number; height: number } | null>(
    null,
  );
  const [room, setRoom] = useState({ width: 0, height: 0 });
  const [fit, setFit] = useState<string | null>("whole");
  const [chosen, setChosen] = useState(1);
  const [turn, setTurn] = useState(0);
  const [full, setFull] = useState(false);

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const follow = new ResizeObserver(() =>
      setRoom({ width: el.clientWidth - EDGE, height: el.clientHeight - EDGE }),
    );
    follow.observe(el);
    return () => follow.disconnect();
  }, []);

  const lying = turn % 180 !== 0;
  const width = (lying ? size?.height : size?.width) ?? 1;
  const height = (lying ? size?.width : size?.height) ?? 1;
  const across = Math.max(room.width / width, 0.01);
  const scale =
    fit === "width"
      ? across
      : fit === "whole"
        ? Math.min(across, Math.max(room.height / height, 0.01), 2)
        : chosen;

  const grow = (next: number) => {
    setFit(null);
    setChosen(Math.min(8, Math.max(0.05, next)));
  };
  usePinch(box, (factor) => grow(scale * factor));

  return (
    <ReaderFrame label={name} full={full} onFull={setFull} primary={false}>
      <Bar>
        <Zoom
          scale={scale}
          fit={fit}
          fits={FITS}
          onScale={grow}
          onFit={setFit}
          onStep={(d) => {
            const next =
              d > 0
                ? STEPS.find((s) => s > scale + 0.005)
                : STEPS.findLast((s) => s < scale - 0.005);
            if (next) grow(next);
          }}
        />
        <div className="flex items-center">
          <BarButton
            icon="rotate"
            label="Tourner"
            onClick={() => setTurn((turn + 90) % 360)}
          />
          <BarLine />
          <FullButton full={full} onFull={setFull} />
        </div>
      </Bar>
      <div
        ref={box}
        className="grid min-h-0 flex-1 touch-pan-x touch-pan-y overflow-auto p-3"
      >
        <div
          className="relative m-auto"
          style={{ width: width * scale, height: height * scale }}
        >
          {/* eslint-disable-next-line @next/next/no-img-element -- signed storage URL */}
          <img
            src={url}
            alt={name}
            onLoad={(e) =>
              setSize({
                width: e.currentTarget.naturalWidth,
                height: e.currentTarget.naturalHeight,
              })
            }
            className={`absolute top-1/2 left-1/2 max-w-none bg-white shadow-md ${size ? "" : "invisible"}`}
            style={{
              width: (size?.width ?? 1) * scale,
              transform: `translate(-50%, -50%) rotate(${turn}deg)`,
            }}
          />
        </div>
      </div>
    </ReaderFrame>
  );
}
