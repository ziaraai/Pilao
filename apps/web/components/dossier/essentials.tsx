"use client";

import { type ReactNode, useState } from "react";

import { useQuestion } from "@/components/dialog";
import { PointComment } from "@/components/dossier/analysis-comments";
import { CalmRow } from "@/components/dossier/calm-row";
import { Lots } from "@/components/dossier/lots";
import { SourceLink } from "@/components/dossier/source";
import { RowMenu } from "@/components/row-menu";
import { Button } from "@/components/ui";
import { commentsAt } from "@/lib/analysis-comments";
import { useMe } from "@/lib/auth";
import { missing, withPrice } from "@/lib/credits";
import { dropAbout, showPassage, useDesk } from "@/lib/desk";
import { essentials, type EssentialId, opinionOf } from "@/lib/essentials";
import { assisted } from "@/lib/modules";
import type { Note, NoteTone } from "@/lib/notes";
import type { Analysis } from "@/lib/types";

/** The blocks of the full analysis a link names: here, the line that says the same. */
export const ROW_ID: Record<EssentialId, string> = {
  todo: "essentiel-faire",
  score: "bloc-criteria",
  send: "bloc-documents",
  dates: "bloc-key",
  watch: "bloc-watch",
};

const GROUND: Record<NoteTone, string> = {
  ok: "bg-brand-green text-brand-navy",
  warning: "bg-amber-100 text-amber-950 ring-1 ring-inset ring-amber-300",
  danger: "bg-red-50 text-red-950 ring-1 ring-inset ring-red-300",
  info: "bg-sidebar text-brand-navy",
  neutral: "bg-sidebar text-brand-navy",
};

/** The analysis, calm (ADR-106): the opinion, then five closed lines. One opens at a time. */
export function Essentials({
  bidId,
  analysis: a,
  notes,
  open,
  onOpen,
  onFull,
  onRun,
  onLots,
  busy,
  children,
  comments,
}: {
  bidId: string;
  analysis: Analysis;
  notes: Note[];
  /** The line open; « comments » and « changes » are drawn by the page. */
  open: EssentialId | "comments" | "changes" | null;
  onOpen: (row: EssentialId | null) => void;
  onFull: () => void;
  onRun: () => Promise<boolean>;
  /** The company said which lots it answers. */
  onLots: () => void;
  /** Read again right now. */
  busy: boolean;
  /** The first line: what changed since the last analysis. */
  children?: ReactNode;
  /** The last line: what the company says of the analysis. */
  comments: ReactNode;
}) {
  const { me, refresh } = useMe();
  const [ask, question] = useQuestion();
  const opinion = opinionOf(a);
  const price = me.credits?.prices.dce_analysis ?? 0;
  const short = me.credits
    ? missing(price, me.credits.total, me.support_email)
    : null;
  return (
    <div className="space-y-5">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-2xl leading-tight font-bold tracking-tight text-balance text-brand-navy @2xl/page:text-3xl">
            {a.lots?.asked
              ? "À quel lot répondez-vous ?"
              : (opinion?.title ?? "L'essentiel du DCE")}
          </h2>
          <p className="mt-1 text-slate-600">
            {a.lots?.asked
              ? `Ce marché a ${a.lots.choices.length} lots. Pilao donne son avis sur le vôtre.`
              : `L'essentiel de la version ${a.dce_version} du DCE`}
          </p>
        </div>
        <RowMenu
          label="Actions sur l'analyse"
          items={[
            {
              label: "Voir l'analyse complète",
              icon: "documents",
              onSelect: onFull,
            },
            ...(busy
              ? []
              : [
                  {
                    label: "Relancer l'analyse",
                    icon: "restore" as const,
                    onSelect: () =>
                      ask(
                        short
                          ? {
                              title: "Vos crédits ne suffisent pas",
                              text: short,
                              confirmLabel: "Compris",
                              onConfirm: () => {},
                            }
                          : {
                              title: "Relancer l'analyse ?",
                              text: "Pilao relit tout le DCE et tient compte de vos commentaires.",
                              confirmLabel: withPrice(
                                "Relancer l'analyse",
                                price,
                              ),
                              onConfirm: async () => {
                                await onRun(); // what went wrong is said above the page
                                refresh(); // the balance shown everywhere follows
                              },
                            },
                      ),
                  },
                ]),
          ]}
        />
      </div>
      {opinion && (
        <div
          className={`flex items-center gap-5 rounded-2xl px-5 py-4 ${GROUND[opinion.tone]}`}
        >
          <p className="shrink-0 text-5xl leading-none font-bold tracking-tighter tabular-nums">
            {opinion.score}
            <span className="ml-0.5 text-base font-semibold tracking-normal">
              /100
            </span>
          </p>
          <p className="min-w-0 text-base leading-snug font-semibold">
            {opinion.reason}
          </p>
        </div>
      )}
      {a.lots && (
        <Lots
          bidId={bidId}
          lots={a.lots}
          busy={busy}
          onChosen={onLots}
          onRun={onRun}
        />
      )}
      <div className="space-y-2">
        {children}
        {essentials(notes).map((row) => (
          <CalmRow
            key={row.id}
            id={ROW_ID[row.id]}
            title={row.title}
            summary={row.summary}
            tag={row.badge}
            open={open === row.id}
            onToggle={() => {
              dropAbout();
              onOpen(open === row.id ? null : row.id);
            }}
          >
            {row.id === "score" && <WeightBar analysis={a} />}
            <ul className="space-y-1">
              {row.notes.map((note) => (
                <NoteLine
                  key={note.key}
                  note={note}
                  analysis={a}
                  beside={assisted(me)}
                />
              ))}
            </ul>
          </CalmRow>
        ))}
        {comments}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="min-w-0 flex-1 basis-64 text-sm text-slate-500">
          Vérifiez avant de vous engager : la décision vous appartient.
        </p>
        <Button variant="secondary" onClick={onFull}>
          Voir l&apos;analyse complète
        </Button>
      </div>
      {question}
    </div>
  );
}

/** One thing to know, with its page. Touched, it is what the assistant is asked about. */
function NoteLine({
  note,
  analysis,
  beside,
}: {
  note: Note;
  analysis: Analysis;
  /** The assistant is there: touching the line says what the next words are about. */
  beside: boolean;
}) {
  const [touched, setTouched] = useState(false);
  const said = `${note.label} : ${note.text}`;
  const chosen = useDesk()?.about === said;
  const commented =
    !!note.point &&
    commentsAt(analysis.comments, note.point, note.item).length > 0;
  const toggle = () => {
    if (window.getSelection()?.toString()) return; // words being copied
    if (chosen) return dropAbout();
    setTouched(true);
    showPassage(said);
  };
  return (
    <li
      className={`relative -mx-2.5 rounded-md px-2.5 py-2 text-[15px] ${chosen ? "bg-sky-50 ring-2 ring-sky-600" : beside ? "hover:bg-slate-50" : ""}`}
    >
      <div
        onClick={beside ? toggle : undefined}
        className={beside ? "cursor-pointer" : ""}
      >
        <span
          className={`block text-sm font-semibold ${note.tone === "danger" ? "text-red-800" : note.tone === "warning" ? "text-amber-900" : "text-slate-600"}`}
        >
          {note.label}
        </span>
        <span className="text-slate-900">{note.text}</span>
        <SourceLink source={note.source} />
      </div>
      {beside && (
        <button
          type="button"
          aria-pressed={chosen}
          aria-label={`En parler à l'assistant : ${note.label}`}
          onClick={toggle}
          className="pointer-events-none absolute inset-0 rounded-md opacity-0 focus-visible:opacity-100 focus-visible:outline-2 focus-visible:outline-brand-navy"
        />
      )}
      {note.point && (!beside || touched || commented) && (
        <div className="relative -ml-3.5 pt-1.5">
          <PointComment
            point={note.point}
            item={note.item}
            label={note.label}
          />
        </div>
      )}
    </li>
  );
}

const PARTS = [
  "bg-brand-navy text-white",
  "bg-brand-green text-brand-navy",
  "bg-sky-200 text-brand-navy",
  "bg-slate-200 text-brand-navy",
];

/** What weighs in the mark, side by side: « Technique 60 % », « Prix 40 % ». */
function WeightBar({ analysis }: { analysis: Analysis }) {
  const parts = (analysis.data?.award_criteria ?? []).filter(
    (c) => (c.weight_pct ?? 0) > 0,
  );
  const total = parts.reduce((n, c) => n + (c.weight_pct ?? 0), 0);
  if (parts.length < 2 || Math.abs(total - 100) > 1) return null; // several lots, or half read
  return (
    <div
      aria-hidden // the lines under it say the same
      className="mt-1 mb-3 flex h-11 overflow-hidden rounded-lg text-sm font-semibold"
    >
      {parts.map((c, i) => (
        <span
          key={i}
          style={{ width: `${c.weight_pct}%` }}
          className={`flex min-w-0 items-center gap-1.5 px-3 ${PARTS[i % PARTS.length]}`}
        >
          <span className="truncate">{c.name}</span>
          <span className="shrink-0">{c.weight_pct} %</span>
        </span>
      ))}
    </div>
  );
}
