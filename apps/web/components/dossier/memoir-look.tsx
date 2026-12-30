"use client";

import { useRef, useState } from "react";

import { CalmRow } from "@/components/dossier/calm-row";
import { Alert } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { layoutLine, LOOKS } from "@/lib/memoir-review";
import type { Memoir, MemoirLayout } from "@/lib/types";

const SWITCHES: {
  key: "cover" | "contents" | "requirements";
  label: string;
}[] = [
  { key: "cover", label: "Page de garde" },
  { key: "contents", label: "Sommaire" },
  {
    key: "requirements",
    label: "Tableau final : où chaque exigence est traitée",
  },
];

/** How the Word and the PDF look (ADR-108): saved at once, the text does not change. */
export function MemoirLook({
  memoir,
  framed,
  onChange,
}: {
  memoir: Memoir;
  /** The buyer gives a frame to fill: that file keeps its own look. */
  framed: boolean;
  onChange: (m: Memoir) => void;
}) {
  const [open, setOpen] = useState(false);
  const save = useAction();
  // shown as soon as it is touched; the last choice wins over a slower answer
  const [wanted, setWanted] = useState<MemoirLayout | null>(null);
  const last = useRef(0);
  const layout = wanted ?? memoir.layout;

  async function choose(change: Partial<MemoirLayout>) {
    const next = { ...layout, ...change, chosen: true };
    const { template, cover, contents, requirements } = next;
    const turn = ++last.current;
    setWanted(next);
    const m = await save.run(() =>
      api<Memoir>(`/memoirs/${memoir.id}/layout`, {
        method: "PUT",
        json: { template, cover, contents, requirements },
      }),
    );
    if (turn !== last.current) return;
    setWanted(null);
    if (m) onChange(m);
  }

  return (
    <CalmRow
      id="bloc-mise-en-page"
      title="Mise en page"
      summary={layoutLine(layout, memoir.max_pages)}
      open={open}
      onToggle={() => setOpen(!open)}
    >
      <fieldset aria-busy={save.busy || undefined}>
        <legend className="text-sm text-slate-600">
          À vos couleurs, avec votre logo. Le texte ne change pas, et votre
          choix est repris pour le prochain mémoire.
          {framed &&
            " Le cadre de l'acheteur, lui, garde sa propre présentation."}
        </legend>
        <div className="mt-4 grid gap-4 @xl/page:grid-cols-2">
          {LOOKS.map((l) => (
            <label
              key={l.key}
              className={`block cursor-pointer rounded-lg border-2 p-3 focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-brand-navy ${
                layout.template === l.key
                  ? "border-brand-navy bg-slate-50"
                  : "border-slate-200 hover:border-slate-400"
              }`}
            >
              {/* eslint-disable-next-line @next/next/no-img-element -- made by Pilao, already small */}
              <img
                src={`/modeles/memoire-${l.key}.webp`}
                alt=""
                width={760}
                height={531}
                className="h-auto w-full rounded border border-slate-200 bg-white"
              />
              <span className="mt-3 flex items-start gap-2">
                <input
                  type="radio"
                  name="memoir-template"
                  className="mt-1"
                  checked={layout.template === l.key}
                  onChange={() => void choose({ template: l.key })}
                />
                <span className="text-sm">
                  <span className="font-semibold text-slate-900">
                    {l.label}
                  </span>
                  <span className="block text-slate-600">{l.text}</span>
                </span>
              </span>
            </label>
          ))}
        </div>
        <div className="mt-4 space-y-2 text-sm text-slate-800">
          {SWITCHES.map((s) => (
            <label key={s.key} className="flex min-h-6 items-start gap-2">
              <input
                type="checkbox"
                className="mt-1"
                checked={layout[s.key]}
                onChange={(e) => void choose({ [s.key]: e.target.checked })}
              />
              <span>{s.label}</span>
            </label>
          ))}
        </div>
      </fieldset>
      {save.error && (
        <div className="mt-3">
          <Alert tone="danger">{save.error}</Alert>
        </div>
      )}
    </CalmRow>
  );
}
