"use client";

import { type ReactNode, useState } from "react";

import { AskButton } from "@/components/assistant/ask-button";
import { Icon } from "@/components/icon";
import { MarkdownBlock, MarkdownText } from "@/components/markdown";
import { PaidButton } from "@/components/paid-button";
import { Alert, Button, Spinner, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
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
import type { Memoir, MemoirComment, MemoirSection } from "@/lib/types";

type Target = { place: number } | "chapter";
type Props = {
  section: MemoirSection;
  highlights: Highlight[];
  onChange: (m: Memoir) => void;
};

/**
 * The text of a chapter, each passage of which can be touched (ADR-078): say what to change and
 * the AI changes that passage and nothing else, or write it oneself. What was asked since the
 * page was opened is answered under its passage; the rest is kept at the end of the chapter.
 */
export function Passages({ section, highlights, onChange }: Props) {
  const content = section.content_md ?? "";
  const found = passages(content);
  const [target, setTarget] = useState<Target | null>(null);
  // the answers already read: those given before the page was opened, those closed since
  const [read, setRead] = useState(
    () =>
      new Set(
        section.comments.filter((c) => c.status !== "working").map((c) => c.id),
      ),
  );
  const fresh = section.comments.filter((c) => !read.has(c.id));
  const at = new Map(fresh.map((c) => [c.id, placeOf(c, found)]));
  const close = (id: string) => setRead((ids) => new Set(ids).add(id));
  const answers = (place: number | null) =>
    fresh
      .filter((c) => at.get(c.id) === place)
      .map((c) => (
        <Answer
          key={c.id}
          comment={c}
          onChange={onChange}
          onClose={() => close(c.id)}
        />
      ));
  const panel = (passage: Passage | null) => (
    <PassagePanel
      key={passage ? passage.text : "chapter"}
      section={section}
      passage={passage}
      onClose={() => setTarget(null)}
      onChange={(m) => {
        setTarget(null);
        onChange(m);
      }}
    />
  );
  const line = (passage: Passage, children: ReactNode) => (
    <Line
      passage={passage}
      open={
        target !== null &&
        target !== "chapter" &&
        target.place === passage.place
      }
      onOpen={(open) => setTarget(open ? { place: passage.place } : null)}
      below={
        <>
          {target !== null &&
            target !== "chapter" &&
            target.place === passage.place &&
            panel(passage)}
          {answers(passage.place)}
        </>
      }
    >
      {children}
    </Line>
  );
  return (
    <div className="space-y-2 text-sm leading-relaxed text-slate-800">
      {grouped(found).map((group) => {
        const [passage] = group;
        if (passage.shape === "title")
          return (
            <div key="title" className="space-y-2">
              <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
                <MarkdownBlock block={parseMarkdown(passage.text)[0]} />
                <button
                  type="button"
                  aria-expanded={target === "chapter"}
                  onClick={() =>
                    setTarget(target === "chapter" ? null : "chapter")
                  }
                  className="inline-flex min-h-8 items-center gap-1 rounded-md px-1.5 text-xs font-semibold text-brand-navy hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-brand-navy"
                >
                  <Icon name="comment" className="h-4 w-4" />
                  Commenter ce chapitre
                </button>
              </div>
              {target === "chapter" && panel(null)}
              {answers(null)}
            </div>
          );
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

/** One passage: touched anywhere it opens; what is missing in it asks to be completed. */
function Line({
  passage,
  open,
  onOpen,
  below,
  children,
}: {
  passage: Passage;
  open: boolean;
  onOpen: (open: boolean) => void;
  below: ReactNode;
  children: ReactNode;
}) {
  const missing = missingIn(passage.text);
  const start = passage.text.replace(/[#*|_-]+/g, " ").trim();
  const name =
    missing ?? (start.length > 60 ? `${start.slice(0, 60)}…` : start);
  return (
    <>
      <div
        onClick={() => {
          // someone selecting words to copy them does not want the panel
          if (!window.getSelection()?.toString()) onOpen(!open);
        }}
        className={`group -mx-2 flex cursor-pointer items-start gap-2 rounded-md px-2 py-1 hover:bg-slate-50 ${open ? "bg-slate-50 ring-1 ring-slate-200" : ""}`}
      >
        <div className="min-w-0 flex-1">{children}</div>
        <button
          type="button"
          aria-expanded={open}
          aria-label={`${missing ? "Compléter" : "Commenter"} : ${name}`}
          title={missing ? undefined : "Commenter ce passage"}
          onClick={(e) => {
            e.stopPropagation();
            onOpen(!open);
          }}
          className={
            missing
              ? "inline-flex min-h-7 shrink-0 items-center rounded-md bg-amber-100 px-2 text-xs font-semibold text-amber-950 ring-1 ring-amber-300 hover:bg-amber-200 focus-visible:outline-2 focus-visible:outline-brand-navy"
              : `inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-slate-500 hover:bg-slate-200 hover:text-brand-navy focus-visible:opacity-100 focus-visible:outline-2 focus-visible:outline-brand-navy ${open ? "" : "opacity-0 group-hover:opacity-100 [@media(hover:none)]:opacity-60"}`
          }
        >
          {missing ? "Compléter" : <Icon name="comment" className="h-4 w-4" />}
        </button>
      </div>
      {below}
    </>
  );
}

/** Say what to change (the AI writes it), or write the passage oneself. */
function PassagePanel({
  section,
  passage,
  onClose,
  onChange,
}: {
  section: MemoirSection;
  passage: Passage | null;
  onClose: () => void;
  onChange: (m: Memoir) => void;
}) {
  const [byHand, setByHand] = useState(false);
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
  const about = passage
    ? `le passage « ${passage.text.replace(/\s+/g, " ").slice(0, 200)} » du chapitre « ${section.title} »`
    : `le chapitre « ${section.title} »`;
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
        {passage && (
          <button
            type="button"
            onClick={() => setByHand(!byHand)}
            className="inline-flex min-h-8 items-center text-xs font-semibold text-brand-navy hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-navy"
          >
            {byHand ? "Dire quoi changer" : "Écrire moi-même"}
          </button>
        )}
        <AskButton
          question={
            missing
              ? `Dans le mémoire, il manque « ${missing} » (chapitre « ${section.title} »). Explique-moi ce qu'il faut et aide-moi à le remplir.`
              : `Je veux changer ${about}. Aide-moi.`
          }
        />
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

/** What became of a comment made since the page was opened. */
function Answer({
  comment,
  onChange,
  onClose,
}: {
  comment: MemoirComment;
  onChange: (m: Memoir) => void;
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
        <div className="mt-1 flex flex-wrap items-center gap-3">
          <Undo comment={comment} onChange={onChange} />
          <button
            type="button"
            onClick={onClose}
            className="inline-flex min-h-8 items-center text-xs font-semibold text-slate-700 hover:underline focus-visible:outline-2 focus-visible:outline-brand-navy"
          >
            Fermer
          </button>
        </div>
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
