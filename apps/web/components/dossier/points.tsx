"use client";

import Link from "next/link";
import { type ReactNode, useId, useState } from "react";

import { AddToProfileDialog } from "@/components/dossier/missing-dialog";
import type { Notify } from "@/components/notice";
import { Alert, Button, buttonClass, Input } from "@/components/ui";
import { api } from "@/lib/api";
import type { Point } from "@/lib/chapters";
import { useAction } from "@/lib/hooks";
import { type Drawer, KIND_META } from "@/lib/missing";
import { asksToKeep, isPerson, leftText } from "@/lib/to-fill";
import type {
  Memoir,
  MemoirSection,
  ToFillChange,
  ToFillRow,
} from "@/lib/types";
import { announceWritten } from "@/lib/written";

const quiet =
  "min-h-9 text-sm font-medium text-slate-700 underline underline-offset-2 disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-brand-navy";

const quoted = (terms: string[]) =>
  terms.map((t) => `« ${t} »`).join(terms.length > 2 ? ", " : " et ");

/**
 * One thing the memoir asks the company (ADR-106), under the passage that holds it: a missing
 * information, a promise, a figure or a name Pilao does not know. The answer goes where
 * « À remplir » puts it: in every chapter and every document that asks for it.
 */
export function PointBox({
  bidId,
  section,
  point,
  row,
  unseen,
  left,
  onChangeWords,
  onChange,
  notify,
}: {
  bidId: string;
  section: MemoirSection;
  point: Point;
  /** Its line of « À remplir »: how it is answered. Undefined: not read yet, or not there. */
  row: ToFillRow | undefined;
  /** Its line speaks of amounts, and this account does not see them (ADR-066). */
  unseen: boolean;
  /** What the whole memoir still asks once this one is settled. */
  left: number;
  /** « Changer »: say it to the assistant, or write it here. */
  onChangeWords: () => void;
  onChange: (m: Memoir) => void;
  notify: Notify;
}) {
  const act = useAction();
  const [adding, setAdding] = useState<Drawer | null>(null);
  const [answer, setAnswer] = useState("");
  const id = useId();
  const after = left > 0 ? `Encore ${left} à voir.` : "Tout est vu.";

  const post = <T,>(path: string, json: object) =>
    api<T>(`/bids/${bidId}/${path}`, { json });

  /** Said at the foot of the page; what can serve again is offered there, not asked. */
  function settled(words: string, change: ToFillChange, key: string) {
    const kept = change.table.rows.find((r) => r.key === key);
    const where = kept && asksToKeep(kept) && !isPerson(kept) && kept.keep_in;
    notify({
      text: leftText(change.left) ?? `${words} ${after}`,
      action: where
        ? {
            label: "Garder pour les prochains dossiers",
            onSelect: () =>
              void post("to-fill/keep", { key, keep: true }).then(
                () => {
                  notify({ text: `C'est gardé : ${where}.` });
                  announceWritten();
                },
                () => notify({ text: "Ce n'est pas gardé. Réessayez." }),
              ),
          }
        : undefined,
    });
    announceWritten(); // the memoir, the documents and the steps hold the answer
  }

  async function fill() {
    if (!row || !answer.trim()) return;
    const change = await act.run(() =>
      post<ToFillChange>("to-fill/answer", { key: row.key, answer }),
    );
    if (change) settled("C'est écrit.", change, row.key);
  }

  /** What the memoir asks there: the sentence taken out, or completed from the profile. */
  async function sentence(path: "remove" | "fill") {
    const done = await act.run(async () => {
      await post(`missing/${path}`, { key: point.key });
      return true;
    });
    if (!done) return;
    notify({
      text:
        path === "remove"
          ? `La phrase est retirée. ${after}`
          : "C'est dans votre profil. Pilao complète la phrase.",
    });
    announceWritten();
  }

  async function right() {
    await act.run(async () => {
      const kept = point.key
        ? await post<ToFillChange>("to-fill/accept", { keys: [point.key] })
        : null;
      if (point.terms.length)
        onChange(
          await api<Memoir>(`/memoir-sections/${section.id}/confirm`, {
            json: { terms: point.terms },
          }),
        );
      if (kept && point.key) settled("C'est noté.", kept, point.key);
      else {
        notify({ text: `C'est noté. ${after}` });
        announceWritten(); // the counters of the dossier
      }
    });
  }

  let question: ReactNode;
  if (point.kind === "missing") {
    const file = row?.form === "vault";
    const other =
      row && row.form !== "words" && row.form !== "vault" ? row.form : null;
    question = (
      <>
        <label
          htmlFor={other || file || unseen ? undefined : id}
          className="block text-sm text-slate-900"
        >
          Il manque : <b className="font-semibold">{point.text}</b>
        </label>
        <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2">
          {unseen ? (
            <p className="text-sm text-slate-700">
              Demandez-le à un compte qui voit les prix.
            </p>
          ) : file ? (
            <Link href="/coffre-fort" className={buttonClass("secondary")}>
              Déposer l&apos;attestation
            </Link>
          ) : other ? (
            <Button variant="secondary" onClick={() => setAdding(other)}>
              {KIND_META[other].button}
            </Button>
          ) : (
            <form
              className="flex min-w-0 flex-1 basis-64 gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                void fill();
              }}
            >
              <Input
                id={id}
                value={answer}
                maxLength={2000}
                placeholder={
                  row?.example ? `ex. ${row.example}` : "Votre réponse"
                }
                className="min-w-0 flex-1 bg-white"
                onChange={(e) => setAnswer(e.target.value)}
              />
              <Button
                type="submit"
                busy={act.busy}
                disabled={!row || !answer.trim()}
              >
                OK
              </Button>
            </form>
          )}
          <button
            type="button"
            className={quiet}
            disabled={act.busy}
            onClick={() => void sentence("remove")}
          >
            Retirer la phrase
          </button>
        </div>
      </>
    );
  } else
    question = (
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="min-w-0 flex-1 basis-56 text-sm text-slate-900">
          {point.kind === "promise" ? (
            <>
              Vous le promettez à l&apos;acheteur.{" "}
              <b className="font-semibold">C&apos;est vrai ?</b>
            </>
          ) : (
            <>
              {quoted(point.terms)} : ni dans le DCE, ni dans votre profil.{" "}
              <b className="font-semibold">C&apos;est juste ?</b>
            </>
          )}
        </p>
        <div className="flex flex-wrap gap-2">
          <Button busy={act.busy} onClick={() => void right()}>
            {point.kind === "promise" ? "Oui, garder" : "Oui, c'est juste"}
          </Button>
          <Button
            variant="secondary"
            disabled={act.busy}
            onClick={onChangeWords}
          >
            Changer
          </Button>
        </div>
      </div>
    );
  return (
    <div
      data-point={point.id}
      className="mb-3 scroll-mt-32 rounded-lg border border-amber-300 bg-amber-50/70 px-3.5 py-3"
    >
      {question}
      {act.error && (
        <div className="mt-2">
          <Alert tone="danger">{act.error}</Alert>
        </div>
      )}
      {adding && (
        <AddToProfileDialog
          kind={adding}
          markerText={adding === row?.kind ? point.text : null}
          onClose={() => setAdding(null)}
          onSaved={() => {
            setAdding(null);
            void sentence("fill");
          }}
        />
      )}
    </div>
  );
}
