"use client";

import Link from "next/link";
import { useId, useState } from "react";

import { AskButton } from "@/components/assistant/ask-button";
import { AddToProfileDialog } from "@/components/dossier/missing-dialog";
import { Alert, Button, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import {
  answersOf,
  canBeNone,
  chosenOf,
  filledLines,
  type LineAnswer,
  lineQuestion,
  missingLines,
  ticked,
  type Typed,
  writeLabel,
} from "@/lib/document-lines";
import { useAction } from "@/lib/hooks";
import { KIND_META } from "@/lib/missing";
import type {
  DocumentKind,
  DocumentLine,
  GeneratedDocument,
} from "@/lib/types";

const linkClass =
  "text-xs text-sky-800 underline disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-brand-navy";

type Answered = (documents: DocumentKind[]) => void;

function putAnswers(bidId: string, answers: LineAnswer[]) {
  return api<DocumentKind[]>(`/bids/${bidId}/documents/answers`, {
    method: "PUT",
    json: { answers },
  });
}

/**
 * What DC1, DC2… still ask (ADR-078): the answers are given here, and one button writes them
 * in every document that asks for them. Below, the lines already filled, which can be
 * corrected for this dossier.
 */
export function DocumentLines({
  bidId,
  name,
  latest,
  onAnswered,
  onProfile,
}: {
  bidId: string;
  name: string;
  latest: GeneratedDocument;
  onAnswered: Answered;
  /** Something was added to the profile: the documents must be made again. */
  onProfile: () => Promise<void>;
}) {
  const missing = missingLines(latest);
  const filled = filledLines(latest);
  const [typed, setTyped] = useState<Record<string, Typed>>({});
  const send = useAction();
  const answers = answersOf(missing, typed);
  const type = (key: string, more: Partial<Typed>) =>
    setTyped((now) => ({ ...now, [key]: { ...now[key], ...more } }));

  async function save(said: LineAnswer[]) {
    const next = await send.run(() => putAnswers(bidId, said));
    if (next) onAnswered(next);
  }

  return (
    <div className="space-y-3">
      {missing.length > 0 && (
        <form
          className="rounded-md border border-slate-200 bg-slate-50 px-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (answers.length > 0) void save(answers);
          }}
        >
          <ul
            aria-label={`Ce qui manque dans ${name}`}
            className="divide-y divide-slate-200"
          >
            {missing.map((line) => (
              <li
                key={line.key}
                className="grid gap-x-6 gap-y-2 py-4 @2xl/page:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]"
              >
                <LineHelp document={name} line={line} onProfile={onProfile} />
                <LineInput
                  line={line}
                  text={typed[line.key]?.text ?? ""}
                  keep={typed[line.key]?.keep ?? line.profile}
                  onChange={(more) => type(line.key, more)}
                />
              </li>
            ))}
          </ul>
          <div className="space-y-2 border-t border-slate-200 py-4">
            {send.error && <Alert tone="danger">{send.error}</Alert>}
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <Button
                type="submit"
                busy={send.busy}
                disabled={answers.length === 0}
              >
                {writeLabel(answers.length)}
              </Button>
              <p className="text-xs text-slate-600">
                Gratuit. Vous pouvez répondre à une partie et revenir plus tard.
              </p>
            </div>
          </div>
        </form>
      )}
      {filled.length > 0 && (
        <details>
          <summary className="cursor-pointer text-sm font-medium text-brand-navy">
            Corriger une ligne déjà remplie ({filled.length})
          </summary>
          <ul className="mt-2 divide-y divide-slate-100 rounded-md border border-slate-200 px-4">
            {filled.map((line) => (
              <FilledLine
                key={line.key}
                bidId={bidId}
                line={line}
                onAnswered={onAnswered}
              />
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** What the line asks, in plain words, and who can help. */
function LineHelp({
  document,
  line,
  onProfile,
}: {
  document: string;
  line: DocumentLine;
  onProfile: () => Promise<void>;
}) {
  const [adding, setAdding] = useState(false);
  const listed = ["staff", "equipment", "reference"].includes(line.drawer);
  return (
    <div className="min-w-0">
      <p className="text-sm font-semibold text-slate-900">{line.label}</p>
      {line.help && <p className="mt-0.5 text-slate-600">{line.help}</p>}
      <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1">
        <AskButton question={lineQuestion(line, document)} />
        {listed && (
          <button
            type="button"
            className={linkClass}
            onClick={() => setAdding(true)}
          >
            {KIND_META[line.drawer].button}
          </button>
        )}
        {line.drawer === "certification" && (
          <Link href="/coffre-fort" className={linkClass}>
            Ouvrir le coffre-fort
          </Link>
        )}
      </div>
      {adding && (
        <AddToProfileDialog
          kind={line.drawer}
          markerText={line.label}
          onClose={() => setAdding(false)}
          onSaved={() => {
            setAdding(false);
            void onProfile();
          }}
        />
      )}
    </div>
  );
}

function FilledLine({
  bidId,
  line,
  onAnswered,
}: {
  bidId: string;
  line: DocumentLine;
  onAnswered: Answered;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(line.value ?? "");
  const [keep, setKeep] = useState(false); // a correction is first for this dossier
  const send = useAction();

  async function put(answer: string | null) {
    const next = await send.run(() =>
      putAnswers(bidId, [
        { key: line.key, answer, keep: keep && line.profile },
      ]),
    );
    if (!next) return;
    setEditing(false);
    onAnswered(next);
  }

  return (
    <li className="space-y-2 py-2.5">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <p className="min-w-0 flex-1 basis-60 whitespace-pre-line">
          <span className="text-slate-600">{line.label} : </span>
          <span className="font-medium text-slate-900">{line.value}</span>
          {line.source && (
            <span className="text-xs text-slate-500"> ({line.source})</span>
          )}
        </p>
        {line.answered && (
          <button
            type="button"
            className={linkClass}
            disabled={send.busy}
            onClick={() => put(null)}
          >
            Retirer ma réponse
          </button>
        )}
        <button
          type="button"
          className={linkClass}
          aria-expanded={editing}
          aria-label={`${editing ? "Fermer" : "Corriger"} : ${line.label}`}
          onClick={() => setEditing(!editing)}
        >
          {editing ? "Fermer" : "Corriger"}
        </button>
      </div>
      {editing && (
        <form
          className="space-y-2 pb-1"
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim()) void put(text.trim());
          }}
        >
          <LineInput
            line={line}
            text={text}
            keep={keep}
            onChange={(more) => {
              if (more.text !== undefined) setText(more.text);
              if (more.keep !== undefined) setKeep(more.keep);
            }}
          />
          <Button type="submit" busy={send.busy} disabled={!text.trim()}>
            Enregistrer
          </Button>
        </form>
      )}
      {send.error && <Alert tone="danger">{send.error}</Alert>}
    </li>
  );
}

/** The answer itself: boxes to tick, or a few words; kept in the profile when it has a place. */
function LineInput({
  line,
  text,
  keep,
  onChange,
}: {
  line: DocumentLine;
  text: string;
  keep: boolean;
  onChange: (more: Partial<Typed>) => void;
}) {
  const id = useId();
  const chosen = chosenOf(line, text);
  return (
    <div className="min-w-0 space-y-2">
      {line.options.length > 0 ? (
        <fieldset>
          <legend className="sr-only">{line.label}</legend>
          {line.options.map((option) => (
            <label
              key={option}
              className="flex min-h-8 cursor-pointer items-start gap-2 py-1 text-sm text-slate-900"
            >
              <input
                type={line.several ? "checkbox" : "radio"}
                name={id}
                className="mt-0.5 h-4 w-4 shrink-0 accent-brand-navy"
                checked={chosen.includes(option)}
                onChange={(e) =>
                  onChange({
                    text: ticked(
                      line,
                      !line.several
                        ? [option]
                        : e.target.checked
                          ? [...chosen, option]
                          : chosen.filter((o) => o !== option),
                    ),
                  })
                }
              />
              {option}
            </label>
          ))}
        </fieldset>
      ) : (
        <Textarea
          aria-label={`Réponse : ${line.label}`}
          value={text}
          maxLength={2000}
          rows={text.length > 70 ? 3 : 1}
          placeholder={line.example ?? "Votre réponse"}
          onChange={(e) => onChange({ text: e.target.value })}
          onKeyDown={(e) => {
            if (e.key !== "Enter" || e.shiftKey) return;
            e.preventDefault();
            e.currentTarget.form?.requestSubmit();
          }}
          className="w-full bg-white"
        />
      )}
      {line.profile && (
        <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-700">
          <input
            type="checkbox"
            className="h-4 w-4 accent-brand-navy"
            checked={keep}
            onChange={(e) => onChange({ keep: e.target.checked })}
          />
          Garder dans mon profil, pour tous mes dossiers
        </label>
      )}
      {canBeNone(line) && !text && (
        <button
          type="button"
          className={linkClass}
          onClick={() => onChange({ text: "Sans objet" })}
        >
          Sans objet
        </button>
      )}
    </div>
  );
}
