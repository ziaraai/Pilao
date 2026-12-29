"use client";

import { useState } from "react";

import { Alert, Badge, Button, Empty, Input, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { formatCents } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { Memoir } from "@/lib/types";

export const OUTLINE_SOURCE: Record<Memoir["outline_source"], string> = {
  rc_imposed: "Le plan demandé par l'acheteur, repris à l'identique",
  org_template: "Le plan de votre mémoire modèle, dans l'ordre des critères",
  sector_default: "Le plan habituel d'un mémoire de nettoyage",
};

type Draft = {
  id?: string;
  title: string;
  requirement_refs: string[];
  word_budget: number;
};

/** The plan before the drafting: titles, order, length, and what each chapter must answer. */
export function OutlineEditor({
  memoir,
  allRefs,
  onSaved,
  onCancel,
}: {
  memoir: Memoir;
  allRefs: { ref: string; text: string }[];
  onSaved: (m: Memoir) => void;
  onCancel: () => void;
}) {
  const [sections, setSections] = useState<Draft[]>(() =>
    memoir.sections.map((s) => ({
      id: s.id,
      title: s.title,
      requirement_refs: s.requirement_refs,
      word_budget: s.word_budget,
    })),
  );
  const [dirty, setDirty] = useState(false);
  const save = useAction();
  const assigned = new Set(sections.flatMap((s) => s.requirement_refs));
  const unassigned = allRefs.filter((r) => !assigned.has(r.ref));
  const textOf = Object.fromEntries(allRefs.map((r) => [r.ref, r.text]));

  function change(i: number, patch: Partial<Draft>) {
    setDirty(true);
    setSections((all) => all.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  }
  function move(i: number, delta: number) {
    setDirty(true);
    setSections((all) => {
      const next = [...all];
      const [item] = next.splice(i, 1);
      next.splice(i + delta, 0, item);
      return next;
    });
  }

  return (
    <div>
      <p className="mb-1 text-sm text-slate-700">
        {OUTLINE_SOURCE[memoir.outline_source]}.
      </p>
      <p className="mb-4 text-xs text-slate-500">
        Environ {sections.reduce((n, s) => n + s.word_budget, 0)} mots (
        {Math.ceil(sections.reduce((n, s) => n + s.word_budget, 0) / 500)}{" "}
        pages)
        {memoir.max_pages ? ` pour ${memoir.max_pages} pages maximum` : ""}.
      </p>
      {memoir.outline_source === "rc_imposed" && (
        <div className="mb-4">
          <Alert tone="warning">
            Plan imposé : en changer les titres ou l&apos;ordre peut vous
            pénaliser.
          </Alert>
        </div>
      )}
      {unassigned.length > 0 && (
        <div className="mb-4">
          <Alert tone="warning">
            Exigences rattachées à aucun chapitre :{" "}
            {unassigned.map((r) => r.ref).join(", ")}.
          </Alert>
        </div>
      )}
      <ol className="space-y-3">
        {sections.map((s, i) => (
          <li
            key={s.id ?? `new-${i}`}
            className="rounded-md p-3 ring-1 ring-slate-200"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="w-6 text-sm font-semibold text-slate-500">
                {i + 1}.
              </span>
              <label htmlFor={`title-${i}`} className="sr-only">
                Titre du chapitre {i + 1}
              </label>
              <Input
                id={`title-${i}`}
                value={s.title}
                onChange={(e) => change(i, { title: e.target.value })}
                className="min-w-64 flex-1"
              />
              <label htmlFor={`words-${i}`} className="sr-only">
                Nombre de mots du chapitre {i + 1}
              </label>
              <Input
                id={`words-${i}`}
                type="number"
                min={50}
                step={50}
                value={s.word_budget}
                onChange={(e) =>
                  change(i, { word_budget: Number(e.target.value) || 50 })
                }
                className="w-24"
              />
              <span className="text-xs text-slate-500">mots</span>
              <span className="flex gap-1">
                <Button
                  variant="ghost"
                  aria-label={`Monter le chapitre ${i + 1}`}
                  disabled={i === 0}
                  onClick={() => move(i, -1)}
                >
                  ↑
                </Button>
                <Button
                  variant="ghost"
                  aria-label={`Descendre le chapitre ${i + 1}`}
                  disabled={i === sections.length - 1}
                  onClick={() => move(i, 1)}
                >
                  ↓
                </Button>
                <Button
                  variant="ghost"
                  aria-label={`Supprimer le chapitre ${i + 1}`}
                  disabled={sections.length === 1}
                  onClick={() => {
                    setDirty(true);
                    setSections((all) => all.filter((_, j) => j !== i));
                  }}
                >
                  ✕
                </Button>
              </span>
            </div>
            {memoir.sections.find((m) => m.id === s.id)?.criterion_ref && (
              <p className="ml-8 mt-1 text-xs text-slate-500">
                Critère :{" "}
                {memoir.sections.find((m) => m.id === s.id)?.criterion_ref}
              </p>
            )}
            <div className="ml-8 mt-2 flex flex-wrap items-center gap-1.5">
              {s.requirement_refs.map((ref) => (
                <span
                  key={ref}
                  title={textOf[ref]}
                  className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-700"
                >
                  {ref}
                  {
                    <button
                      type="button"
                      aria-label={`Retirer ${ref}`}
                      onClick={() =>
                        change(i, {
                          requirement_refs: s.requirement_refs.filter(
                            (r) => r !== ref,
                          ),
                        })
                      }
                    >
                      ×
                    </button>
                  }
                </span>
              ))}
              {allRefs.length > 0 && (
                <>
                  <label htmlFor={`add-${i}`} className="sr-only">
                    Ajouter une exigence au chapitre {i + 1}
                  </label>
                  <Select
                    id={`add-${i}`}
                    value=""
                    className="w-auto py-1 text-xs"
                    onChange={(e) =>
                      e.target.value &&
                      change(i, {
                        requirement_refs: [
                          ...s.requirement_refs,
                          e.target.value,
                        ],
                      })
                    }
                  >
                    <option value="">+ exigence</option>
                    {allRefs
                      .filter((r) => !s.requirement_refs.includes(r.ref))
                      .map((r) => (
                        <option key={r.ref} value={r.ref}>
                          {r.ref} — {r.text.slice(0, 60)}
                        </option>
                      ))}
                  </Select>
                </>
              )}
            </div>
          </li>
        ))}
      </ol>
      <div className="mt-3">
        <Button
          variant="secondary"
          onClick={() => {
            setDirty(true);
            setSections((all) => [
              ...all,
              {
                title: "Nouveau chapitre",
                requirement_refs: [],
                word_budget: 300,
              },
            ]);
          }}
        >
          Ajouter un chapitre
        </Button>
      </div>
      {save.error && (
        <div className="mt-3">
          <Alert tone="danger">{save.error}</Alert>
        </div>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        <Button
          busy={save.busy}
          disabled={!dirty}
          onClick={async () => {
            const m = await save.run(() =>
              api<Memoir>(`/memoirs/${memoir.id}/outline`, {
                method: "PUT",
                json: { sections },
              }),
            );
            if (m) onSaved(m);
          }}
        >
          Enregistrer le plan
        </Button>
        <Button variant="ghost" onClick={onCancel}>
          {dirty ? "Annuler" : "Fermer"}
        </Button>
      </div>
    </div>
  );
}

/** « 3 citées sur 5 ». */
export function referencesLine(memoir: Memoir): string {
  const all = memoir.references.length;
  if (!all) return "Aucun chantier dans votre profil";
  const n = memoir.references.filter((r) => r.selected).length;
  return `${n} cité${n > 1 ? "s" : ""} sur ${all}`;
}

/** The sites of the profile the memoir may cite, with why each one fits. */
export function ReferencesList({
  memoir,
  editable,
  onChange,
}: {
  memoir: Memoir;
  editable: boolean;
  onChange: (m: Memoir) => void;
}) {
  const save = useAction();
  return (
    <>
      {memoir.references.length === 0 ? (
        <Empty>
          Aucune référence dans votre profil : ajoutez vos chantiers dans Profil
          pour les citer.
        </Empty>
      ) : (
        <ul className="divide-y divide-slate-100">
          {memoir.references.map((r) => (
            <li
              key={r.id}
              className="flex flex-wrap items-start gap-3 py-2 text-sm"
            >
              <input
                id={`ref-${r.id}`}
                type="checkbox"
                className="mt-1"
                checked={r.selected}
                disabled={!editable || save.busy}
                onChange={async (e) => {
                  const ids = memoir.references
                    .filter((x) =>
                      x.id === r.id ? e.target.checked : x.selected,
                    )
                    .map((x) => x.id);
                  const m = await save.run(() =>
                    api<Memoir>(`/memoirs/${memoir.id}/references`, {
                      method: "PUT",
                      json: { reference_ids: ids },
                    }),
                  );
                  if (m) onChange(m);
                }}
              />
              <label htmlFor={`ref-${r.id}`} className="flex-1">
                <span className="font-medium">{r.title}</span> — {r.client_name}
                {r.year && `, ${r.year}`}
                {r.amount_cents != null && `, ${formatCents(r.amount_cents)}`}
                <span className="mt-1 flex flex-wrap gap-1">
                  {r.reasons.map((why) => (
                    <Badge key={why} tone="info">
                      {why}
                    </Badge>
                  ))}
                </span>
              </label>
            </li>
          ))}
        </ul>
      )}
      {save.error && (
        <div className="mt-3">
          <Alert tone="danger">{save.error}</Alert>
        </div>
      )}
      <p className="mt-3 text-xs text-slate-500">
        Seules vos propres références sont proposées : aucune n&apos;est
        inventée.
      </p>
    </>
  );
}
