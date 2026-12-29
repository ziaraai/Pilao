"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";

import { PointBox } from "@/components/dossier/points";
import { MarkdownBlock, MarkdownText } from "@/components/markdown";
import type { Notify } from "@/components/notice";
import { PaidButton } from "@/components/paid-button";
import { Alert, Button, Spinner, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useMe } from "@/lib/auth";
import {
  type Change,
  type Point,
  pointsLeft,
  pointsOf,
  shownChanges,
  wordDiff,
} from "@/lib/chapters";
import { askChange, dropAbout, showPassage, useDesk } from "@/lib/desk";
import { formatDateTime } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import { type Highlight, parseMarkdown } from "@/lib/markdown";
import {
  becameOf,
  grouped,
  missingIn,
  type Passage,
  passages,
  placeOf,
  withPassage,
} from "@/lib/passages";
import type {
  Memoir,
  MemoirComment,
  MemoirSection,
  ToFillTable,
} from "@/lib/types";

/** What is to see stands out in the text; the rest of the chapter is only read. */
const highlightsOf = (points: Point[], section: MemoirSection): Highlight[] => {
  const asked = new Set(points.flatMap((p) => p.terms));
  return section.flags.flatMap((f): Highlight[] => {
    if (!f.term) return [];
    const { term, type: kind } = f;
    if (kind === "commitment") return f.key ? [{ term, kind }] : [];
    if (kind !== "number" && kind !== "name") return [];
    return asked.has(term) ? [{ term, kind }] : [];
  });
};

/**
 * The text of an open chapter (ADR-106): what it asks is under the passage that asks it, what
 * was just changed shows its old and new words. Touching a passage makes it what the next words
 * to the assistant are about; without the assistant, the same correction opens here (ADR-078).
 */
export function Passages({
  bidId,
  section,
  sections,
  table,
  assisted,
  onChange,
  notify,
}: {
  bidId: string;
  section: MemoirSection;
  /** The whole memoir: what it still asks is said after each answer. */
  sections: MemoirSection[];
  table: ToFillTable | undefined;
  /** The assistant is beside: one says there what to change. */
  assisted: boolean;
  onChange: (m: Memoir) => void;
  notify: Notify;
}) {
  const { me } = useMe();
  const content = section.content_md ?? "";
  const found = passages(content);
  const points = pointsOf(section);
  const highlights = highlightsOf(points, section);
  const changes = shownChanges(section);
  const left = Math.max(0, pointsLeft(sections) - 1);
  const about = useDesk()?.about ?? null;
  const [target, setTarget] = useState<number | null>(null); // the panel open here
  // the answers already read: those given before the chapter was opened, those closed since
  const [read, setRead] = useState(
    () =>
      new Set(
        section.comments.filter((c) => c.status !== "working").map((c) => c.id),
      ),
  );
  const fresh = section.comments.filter((c) => !read.has(c.id));
  // a change shows in the text itself, and so does its undoing: only what changed nothing is
  // told apart
  const told = fresh.filter(
    (c) => (c.outcome !== "changed" || c.status !== "done") && !c.undone,
  );
  const at = new Map(told.map((c) => [c.id, placeOf(c, found)]));
  const answers = (place: number | null) =>
    told
      .filter((c) => at.get(c.id) === place)
      .map((c) => (
        <Answer
          key={c.id}
          comment={c}
          onClose={() => setRead((ids) => new Set(ids).add(c.id))}
        />
      ));
  const rowOf = ({ kind, key }: Point) =>
    kind === "missing" && key
      ? table?.rows.find((r) => r.markers.includes(key))
      : undefined;
  const asked = (place: number | null, passage: Passage | null) =>
    points
      .filter((p) => p.place === place)
      .map((p) => (
        <PointBox
          key={p.id}
          bidId={bidId}
          section={section}
          point={p}
          row={rowOf(p)}
          unseen={
            p.kind === "missing" && !me.sees_prices && !!table && !rowOf(p)
          }
          left={left}
          onChange={onChange}
          onChangeWords={() => {
            if (assisted) askChange(passage?.text ?? p.text);
            else if (passage) setTarget(passage.place);
          }}
          notify={notify}
        />
      ));

  // what was just written is brought into view, once
  const box = useRef<HTMLDivElement>(null);
  const written = [...changes.at.values()].find((c) =>
    fresh.some((f) => f.id === c.comment.id),
  )?.comment.id;
  useEffect(() => {
    if (written)
      box.current
        ?.querySelector(`[data-change="${written}"]`)
        ?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [written]);

  const line = (passage: Passage, children: ReactNode) => {
    const change = changes.at.get(passage.place);
    const chosen = assisted ? about === passage.text : target === passage.place;
    return (
      <>
        <Line
          passage={passage}
          open={chosen}
          pointed={points.some((p) => p.place === passage.place)}
          changed={!!change}
          onOpen={(open) => {
            setTarget(open && !assisted ? passage.place : null);
            if (!assisted) return;
            if (open) showPassage(passage.text);
            else dropAbout();
          }}
        >
          {change ? (
            <Rewritten
              change={change}
              passage={passage}
              fresh={fresh.some((f) => f.id === change.comment.id)}
            />
          ) : (
            children
          )}
        </Line>
        {change?.last && (
          <KeepOrUndo
            comment={change.comment}
            by={assisted ? "l'assistant" : "Pilao"}
            onChange={onChange}
          />
        )}
        {assisted && chosen && target !== passage.place && (
          <button
            type="button"
            onClick={() => setTarget(passage.place)}
            className="mb-2 min-h-9 text-sm font-medium text-slate-700 underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-brand-navy"
          >
            Écrire ce passage moi-même
          </button>
        )}
        {target === passage.place && (
          <PassagePanel
            key={passage.text}
            section={section}
            passage={passage}
            byHandOnly={assisted}
            onClose={() => setTarget(null)}
            onChange={(m) => {
              setTarget(null);
              dropAbout();
              onChange(m);
            }}
          />
        )}
        {/* one question at a time: first, does the change stay? */}
        {!change && asked(passage.place, passage)}
        {answers(passage.place)}
      </>
    );
  };
  return (
    <div
      ref={box}
      className="max-w-3xl space-y-1.5 text-[15px] leading-relaxed text-slate-800"
    >
      {changes.removed.map(({ comment, old }) => (
        <div key={comment.id} data-change={comment.id}>
          <p className="rounded-md bg-slate-50 px-3 py-2 text-sm text-slate-500">
            <del>{old.join(" ")}</del>
          </p>
          <KeepOrUndo
            comment={comment}
            taken
            by={assisted ? "l'assistant" : "Pilao"}
            onChange={onChange}
          />
        </div>
      ))}
      {asked(null, null)}
      {answers(null)}
      {grouped(found).map((group) => {
        const [passage] = group;
        if (passage.shape === "title") return null; // the line that opened it says it
        if (passage.shape !== "item")
          return (
            <div key={passage.place}>
              {line(
                passage,
                <MarkdownBlock
                  block={parseMarkdown(passage.text)[0]}
                  highlights={highlights}
                />,
              )}
            </div>
          );
        const Tag = passage.ordered ? "ol" : "ul";
        return (
          <Tag
            key={passage.place}
            className={`pl-5 ${passage.ordered ? "list-decimal" : "list-disc"}`}
          >
            {group.map((p) => {
              const block = parseMarkdown(p.text)[0];
              return (
                <li key={p.place}>
                  {line(
                    p,
                    <MarkdownText
                      parts={block.type === "list" ? block.items[0] : []}
                      terms={highlights}
                    />,
                  )}
                </li>
              );
            })}
          </Tag>
        );
      })}
    </div>
  );
}

/** One passage: touched anywhere, it is the one spoken about. */
function Line({
  passage,
  open,
  pointed,
  changed,
  onOpen,
  children,
}: {
  passage: Passage;
  open: boolean;
  pointed: boolean;
  changed: boolean;
  onOpen: (open: boolean) => void;
  children: ReactNode;
}) {
  const start = passage.text.replace(/[#*|_-]+/g, " ").trim();
  const name = start.length > 60 ? `${start.slice(0, 60)}…` : start;
  const ground = open
    ? "bg-sky-50 ring-2 ring-sky-600"
    : changed
      ? "bg-emerald-50"
      : pointed
        ? "bg-amber-50"
        : "hover:bg-slate-50";
  return (
    <div
      onClick={() => {
        // someone selecting words to copy them does not mean to touch the passage
        if (!window.getSelection()?.toString()) onOpen(!open);
      }}
      className={`relative -mx-2.5 cursor-pointer rounded-md px-2.5 py-1.5 ${ground}`}
    >
      {children}
      {/* for the keyboard and the readers of the screen: the text itself stays bare */}
      <button
        type="button"
        aria-pressed={open}
        aria-label={`Changer : ${name}`}
        onClick={(e) => {
          e.stopPropagation();
          onOpen(!open);
        }}
        className="pointer-events-none absolute inset-0 rounded-md opacity-0 focus-visible:opacity-100 focus-visible:outline-2 focus-visible:outline-brand-navy"
      />
    </div>
  );
}

/** The old words struck out, the new ones in green, written as they are read. */
function Rewritten({
  change,
  passage,
  fresh,
}: {
  change: Change;
  passage: Passage;
  /** Just written, before the reader's eyes. */
  fresh: boolean;
}) {
  const added = "bg-emerald-200/70 text-emerald-950 no-underline";
  if (passage.shape === "table")
    return (
      <div data-change={change.comment.id}>
        <MarkdownBlock block={parseMarkdown(passage.text)[0]} />
      </div>
    );
  const pieces = wordDiff(change.old, passage.text);
  const words = pieces
    .filter((p) => p.t === "add")
    .reduce((n, p) => n + p.v.split(" ").length, 0);
  const step = Math.min(70, 2500 / Math.max(words, 1)); // ms: never more than a breath
  let said = 0;
  return (
    <p data-change={change.comment.id}>
      {pieces.map((piece, i) => (
        <span key={i}>
          {i > 0 && " "}
          {piece.t === "same" ? (
            piece.v
          ) : piece.t === "del" ? (
            <del className="text-slate-500">{piece.v}</del>
          ) : (
            <ins className={`box-decoration-clone rounded px-0.5 ${added}`}>
              {fresh
                ? piece.v.split(" ").map((word, j) => (
                    <span
                      key={j}
                      className="motion-safe:animate-[written_0.2s_ease-out_both]"
                      style={{
                        animationDelay: `${Math.round(said++ * step)}ms`,
                      }}
                    >
                      {j > 0 && " "}
                      {word}
                    </span>
                  ))
                : piece.v}
            </ins>
          )}
        </span>
      ))}
    </p>
  );
}

/** Under a change: it stays, or the former words come back. */
function KeepOrUndo({
  comment,
  taken = false,
  by,
  onChange,
}: {
  comment: MemoirComment;
  /** A passage taken out. */
  taken?: boolean;
  by: string;
  onChange: (m: Memoir) => void;
}) {
  const act = useAction();
  const send = async (what: "keep" | "undo") => {
    const next = await act.run(() =>
      api<Memoir>(`/memoir-comments/${comment.id}/${what}`, { method: "POST" }),
    );
    if (next) onChange(next);
  };
  const word = taken
    ? "Retiré"
    : comment.old_text.some(Boolean)
      ? "Changé"
      : "Ajouté";
  return (
    <div className="-mx-2.5 -mt-1.5 mb-2 rounded-b-md bg-emerald-50 px-2.5 py-2">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className="min-w-0 flex-1 basis-40 text-sm font-semibold text-emerald-900">
          {word} par {by}
        </span>
        <div className="flex gap-2">
          <Button busy={act.busy} onClick={() => void send("keep")}>
            Garder
          </Button>
          {comment.can_undo && (
            <Button
              variant="secondary"
              disabled={act.busy}
              onClick={() => void send("undo")}
            >
              Annuler
            </Button>
          )}
        </div>
      </div>
      {act.error && (
        <p role="alert" className="mt-1 text-sm text-red-800">
          {act.error}
        </p>
      )}
    </div>
  );
}

/** Say what to change (the AI writes it), or write the passage oneself. */
export function PassagePanel({
  section,
  passage,
  byHandOnly = false,
  onClose,
  onChange,
}: {
  section: MemoirSection;
  /** null: the whole chapter. */
  passage: Passage | null;
  /** The assistant is beside: it is told there what to change. */
  byHandOnly?: boolean;
  onClose: () => void;
  onChange: (m: Memoir) => void;
}) {
  const [byHand, setByHand] = useState(byHandOnly);
  const [text, setText] = useState("");
  const [own, setOwn] = useState(passage?.text ?? "");
  const send = useAction();
  const missing = passage ? missingIn(passage.text) : null;
  const comment = async () => {
    const next = await send.run(() =>
      api<Memoir>(`/memoir-sections/${section.id}/comments`, {
        method: "POST",
        json: {
          text,
          passage: passage?.text ?? null,
          place: passage?.place ?? null,
        },
      }),
    );
    if (next) onChange(next);
  };
  const write = async (words: string) => {
    if (!passage) return;
    const next = await send.run(() =>
      api<Memoir>(`/memoir-sections/${section.id}`, {
        method: "PUT",
        json: {
          body_md: withPassage(section.content_md ?? "", passage, words),
          base_revision: section.revision,
        },
      }),
    );
    if (next) onChange(next);
  };
  return (
    <div
      className="my-2 max-w-2xl space-y-2 rounded-md bg-white p-3 text-left ring-1 ring-slate-200"
      onKeyDown={(e) => {
        if (e.key === "Escape") onClose();
      }}
    >
      {byHand && passage ? (
        <Textarea
          autoFocus
          rows={Math.min(12, Math.max(3, Math.ceil(own.length / 80)))}
          maxLength={20000}
          aria-label="Texte du passage"
          value={own}
          onChange={(e) => setOwn(e.target.value)}
        />
      ) : (
        <Textarea
          autoFocus
          rows={2}
          maxLength={2000}
          aria-label={
            missing
              ? `Votre réponse : ${missing}`
              : passage
                ? "Ce qu'il faut changer dans ce passage"
                : "Ce qu'il faut changer dans ce chapitre"
          }
          placeholder={
            missing
              ? `Votre réponse : ${missing}`
              : passage
                ? "Ex. : c'est sous 1 heure, pas 2. Ou : trop long, garde l'essentiel."
                : "Ex. : nous n'avons pas d'autolaveuse, retire-la partout."
          }
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      )}
      <div className="flex flex-wrap items-center gap-2">
        {byHand ? (
          <>
            <Button
              busy={send.busy}
              disabled={!own.trim() || own.trim() === passage?.text}
              onClick={() => write(own)}
            >
              Enregistrer
            </Button>
            <Button
              variant="secondary"
              disabled={send.busy}
              onClick={() => write("")}
            >
              Supprimer ce passage
            </Button>
          </>
        ) : (
          <PaidButton
            action="passage_change"
            label={
              missing
                ? "Compléter"
                : passage
                  ? "Corriger ce passage"
                  : "Corriger ce chapitre"
            }
            busy={send.busy}
            disabled={!text.trim()}
            onClick={comment}
          />
        )}
        <Button variant="ghost" onClick={onClose}>
          Fermer
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        {passage && !byHandOnly && (
          <button
            type="button"
            onClick={() => setByHand(!byHand)}
            className="inline-flex min-h-8 items-center text-xs font-semibold text-brand-navy hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-navy"
          >
            {byHand ? "Dire quoi changer" : "Écrire moi-même"}
          </button>
        )}
      </div>
      {!byHand && (
        <p className="text-xs text-slate-500">
          {passage
            ? "Seul ce passage change. Vous pourrez annuler."
            : "Seuls les passages concernés changent. Vous pourrez annuler."}
        </p>
      )}
      {send.error && <Alert tone="danger">{send.error}</Alert>}
    </div>
  );
}

/** What became of a request that did not change the text: under way, refused, failed. */
function Answer({
  comment,
  onClose,
}: {
  comment: MemoirComment;
  onClose: () => void;
}) {
  const failed = comment.status === "error";
  return (
    <div
      aria-live="polite"
      className={`my-2 max-w-2xl rounded-md border-l-4 px-3 py-2 text-left text-sm ${failed ? "border-red-500 bg-red-50" : "border-brand-navy bg-slate-50"}`}
    >
      <p className="text-xs text-slate-600">« {comment.text} »</p>
      <p className="mt-0.5 flex items-center gap-2 text-slate-900">
        {comment.status === "working" && <Spinner />}
        {becameOf(comment)}
      </p>
      {comment.status !== "working" && (
        <button
          type="button"
          onClick={onClose}
          className="mt-1 inline-flex min-h-8 items-center text-xs font-semibold text-slate-700 hover:underline focus-visible:outline-2 focus-visible:outline-brand-navy"
        >
          Fermer
        </button>
      )}
    </div>
  );
}

function Undo({
  comment,
  onChange,
}: {
  comment: MemoirComment;
  onChange: (m: Memoir) => void;
}) {
  const undo = useAction();
  if (!comment.can_undo) return null;
  return (
    <>
      <Button
        variant="secondary"
        className="px-2 py-1 text-xs"
        busy={undo.busy}
        onClick={async () => {
          const next = await undo.run(() =>
            api<Memoir>(`/memoir-comments/${comment.id}/undo`, {
              method: "POST",
            }),
          );
          if (next) onChange(next);
        }}
      >
        Annuler la correction
      </Button>
      {undo.error && (
        <span role="alert" className="text-xs text-red-800">
          {undo.error}
        </span>
      )}
    </>
  );
}

/** Every comment made on this chapter, and what it became. */
export function ChapterComments({
  comments,
  onChange,
}: {
  comments: MemoirComment[];
  onChange: (m: Memoir) => void;
}) {
  if (comments.length === 0) return null;
  return (
    <details className="text-sm">
      <summary className="cursor-pointer font-medium text-brand-navy">
        Vos commentaires ({comments.length})
      </summary>
      <ul className="mt-2 divide-y divide-slate-100">
        {comments.map((c) => (
          <li key={c.id} className="space-y-1 py-2">
            <p>
              « {c.text} »{" "}
              <span className="text-xs text-slate-500">
                {formatDateTime(c.created_at)}
              </span>
            </p>
            <p className="text-slate-600">{becameOf(c)}</p>
            <Undo comment={c} onChange={onChange} />
          </li>
        ))}
      </ul>
      <p className="mt-1 text-xs text-slate-500">
        Si vous régénérez ce chapitre, la nouvelle version en tient compte.
      </p>
    </details>
  );
}
