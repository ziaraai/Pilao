"use client";

import { useEffect, useRef, useState } from "react";

import type { PdfFile } from "@/lib/pdf";

const WIDTH = 116; // px

/** The small pages, one drawing at a time: those in sight only. */
export function Thumbs({
  file,
  page,
  onGo,
}: {
  file: PdfFile;
  page: number;
  onGo: (page: number) => void;
}) {
  const list = useRef<HTMLDivElement>(null);
  const [ratio, setRatio] = useState(1.414); // an A4, until the first page is known

  useEffect(() => {
    const root = list.current;
    if (!root) return;
    let stopped = false;
    let line = Promise.resolve();
    const sharp = Math.min(window.devicePixelRatio || 1, 2);
    const wanted = new Set<Element>();

    async function draw(box: Element) {
      if (stopped || !wanted.has(box)) return; // scrolled past meanwhile
      const canvas = box.querySelector("canvas");
      if (!canvas || canvas.dataset.done) return;
      const sheet = await file.getPage(Number((box as HTMLElement).dataset.n));
      if (stopped) return;
      const plain = sheet.getViewport({ scale: 1 });
      const viewport = sheet.getViewport({
        scale: (WIDTH * sharp) / plain.width,
      });
      canvas.width = Math.round(viewport.width);
      canvas.height = Math.round(viewport.height);
      canvas.style.aspectRatio = `${plain.width} / ${plain.height}`;
      canvas.dataset.done = "yes";
      await sheet.render({ canvas, viewport }).promise;
    }

    void file.getPage(1).then((first) => {
      const { width, height } = first.getViewport({ scale: 1 });
      if (!stopped) setRatio(height / width);
    });
    const watch = new IntersectionObserver(
      (seen) => {
        for (const { target, isIntersecting } of seen) {
          if (!isIntersecting) {
            wanted.delete(target);
            continue;
          }
          wanted.add(target);
          line = line.then(() => draw(target)).catch(() => undefined);
        }
      },
      { root, rootMargin: "200px 0px" },
    );
    for (const box of root.querySelectorAll("[data-n]")) watch.observe(box);
    return () => {
      stopped = true;
      watch.disconnect();
    };
  }, [file]);

  useEffect(() => {
    const root = list.current;
    const box = root?.querySelector<HTMLElement>(`[data-n="${page}"]`);
    if (!root || !box) return;
    const above = box.offsetTop - root.scrollTop;
    if (above < 0 || above + box.offsetHeight > root.clientHeight)
      root.scrollTop = box.offsetTop - root.clientHeight / 3;
  }, [page]);

  return (
    <div
      ref={list}
      aria-label="Toutes les pages"
      role="navigation"
      className="absolute inset-y-0 left-0 z-10 w-40 overflow-y-auto border-r border-slate-300 bg-slate-100 py-3 shadow-lg @3xl/reader:relative @3xl/reader:shadow-none"
    >
      {Array.from({ length: file.numPages }, (_, i) => i + 1).map((n) => (
        <button
          key={n}
          type="button"
          data-n={n}
          aria-label={`Page ${n}`}
          aria-current={n === page ? "page" : undefined}
          onClick={() => onGo(n)}
          className="group mx-auto mb-3 block w-[116px] rounded-sm focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brand-navy"
        >
          <canvas
            style={{ aspectRatio: `1 / ${ratio}` }}
            className={`block w-full rounded-sm bg-white shadow-sm ring-offset-2 ring-offset-slate-100 ${
              n === page
                ? "ring-2 ring-brand-navy"
                : "ring-1 ring-slate-300 group-hover:ring-slate-500"
            }`}
          />
          <span
            className={`mt-1.5 block text-center text-xs tabular-nums ${n === page ? "font-semibold text-brand-navy" : "text-slate-600"}`}
          >
            {n}
          </span>
        </button>
      ))}
    </div>
  );
}
