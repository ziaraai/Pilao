"use client";

import { useSearchParams } from "next/navigation";
import { createContext, useContext, useEffect, useRef, useState } from "react";

import { CalmRow } from "@/components/dossier/calm-row";
import { SourceLink } from "@/components/dossier/source";
import { Icon } from "@/components/icon";
import { PaidButton } from "@/components/paid-button";
import { Alert, Badge, Button, Spinner, Textarea } from "@/components/ui";
import {
  commentsAt,
  commentsElsewhere,
  commentsLine,
  followUp,
  lotSentence,
  outcome,
  placeholder,
  relaunch,
  WHOLE,
} from "@/lib/analysis-comments";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { Analysis, AnalysisComment } from "@/lib/types";

type Context = {
  bidId: string;
  comments: AnalysisComment[];
  /** The analysis as the server gives it back after a comment. */
  onChange: (next: Analysis) => void;
};
const CommentsContext = createContext<Context | null>(null);

/** Wraps the analysis: every point in it can carry a <PointComment> (ADR-068). */
export function CommentsProvider({
  children,
  ...value
}: Context & { children: React.ReactNode }) {
  return <CommentsContext value={value}>{children}</CommentsContext>;
}

/**
 * « Commenter » beside a point, and under it what was said: the AI reads the DCE again for this
 * point only, then the point is corrected in place; or « Noter »: the comment waits, free, for
 * the next analysis (ADR-074).
 */
export function PointComment({
  point,
  item,
  label,
  button = "Commenter",
}: {
  point: string;
  item?: string;
  /** What is commented, for a screen reader. */
  label: string;
  button?: string;
}) {
  const ctx = useContext(CommentsContext);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const send = useAction();
  if (!ctx) return null;
  const thread = commentsAt(ctx.comments, point, item);
  const reading = thread.some((c) => c.status === "reading");
  const failed = thread.find((c) => c.status === "error");
  const submit = async (later: boolean) => {
    const next = await send.run(() =>
      api<Analysis>(`/bids/${ctx.bidId}/analysis/comments`, {
        method: "POST",
        json: { point, item: item ?? null, text, later },
      }),
    );
    if (!next) return;
    setText("");
    setOpen(false);
    ctx.onChange(next);
  };
  return (
    <>
      {!reading && (
        <button
          type="button"
          aria-expanded={open}
          aria-label={`${button} : ${label}`}
          onClick={() => {
            if (!open && !text && failed) setText(failed.text); // try again
            setOpen(!open);
          }}
          className="-my-1.5 ml-2 inline-flex min-h-8 items-center gap-1 rounded-md px-1.5 align-middle text-xs font-semibold text-brand-navy hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-brand-navy"
        >
          <Icon name="comment" className="h-4 w-4" />
          {button}
        </button>
      )}
      {open && !reading && (
        <div className="mt-2 max-w-2xl space-y-2">
          <Textarea
            autoFocus
            rows={2}
            maxLength={1000}
            aria-label={`Votre commentaire : ${label}`}
            placeholder={placeholder(point)}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <div className="flex flex-wrap items-start gap-2">
            <PaidButton
              action="point_review"
              label="Valider"
              busy={send.busy}
              disabled={!text.trim()}
              onClick={() => submit(false)}
            />
            <Button
              variant="secondary"
              disabled={send.busy || !text.trim()}
              onClick={() => submit(true)}
            >
              Noter pour plus tard
            </Button>
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Fermer
            </Button>
          </div>
          <p className="text-xs text-slate-500">
            Valider : l&apos;IA relit ce point maintenant, une minute environ.
            Noter : gratuit, la prochaine analyse en tiendra compte.
          </p>
          {send.error && <Alert tone="danger">{send.error}</Alert>}
        </div>
      )}
      {thread.length > 0 && (
        <div className="mt-2 space-y-2" aria-live="polite">
          {thread.map((c) => (
            <CommentCard key={c.id} comment={c} />
          ))}
        </div>
      )}
    </>
  );
}

function CommentCard({
  comment: c,
  named = false,
}: {
  comment: AnalysisComment;
  /** Away from its point: says which one. */
  named?: boolean;
}) {
  const ctx = useContext(CommentsContext);
  const act = useAction();
  // written by the assistant, which opens the analysis at it (ADR-077)
  const wanted = useSearchParams().get("commentaire") === c.id;
  const card = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (wanted) card.current?.scrollIntoView({ block: "center" });
  }, [wanted]);
  if (!ctx) return null;
  const { label, tone } = outcome(c);
  const base = `/bids/${ctx.bidId}/analysis/comments/${c.id}`;
  const run = async (path: string, method: "POST" | "DELETE") => {
    const next = await act.run(() => api<Analysis>(path, { method }));
    if (next) ctx.onChange(next);
  };
  return (
    <div
      ref={card}
      className={`max-w-2xl rounded-md bg-slate-50 px-3 py-2 text-sm ring-inset ${wanted ? "ring-2 ring-brand-navy" : "ring-1 ring-slate-200"}`}
    >
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Badge tone={tone}>{label}</Badge>
        {named && <span className="font-semibold">{c.label}</span>}
        <span className="text-xs text-slate-500">
          {c.author ? `${c.author}, ` : ""}
          {formatDateTime(c.created_at)}
        </span>
      </div>
      <p className="mt-1 text-slate-600">« {c.text} »</p>
      {c.status === "reading" && (
        <p className="mt-1 flex items-center gap-2 text-slate-700">
          <Spinner /> Pilao relit le DCE pour ce point…
        </p>
      )}
      {c.error && <p className="mt-1 text-red-800">{c.error}</p>}
      {c.answer && (
        <p className="mt-1 font-medium text-slate-900">
          {c.answer}
          <SourceLink source={c.source} />
        </p>
      )}
      {c.status !== "reading" && (
        <div className="mt-1 flex flex-wrap items-center gap-2">
          {c.can_validate && (
            <PaidButton
              action="point_review"
              label="Valider"
              busy={act.busy}
              onClick={() => run(`${base}/validate`, "POST")}
            />
          )}
          {c.can_keep && (
            <Button
              variant="secondary"
              busy={act.busy}
              onClick={() => run(`${base}/keep`, "POST")}
            >
              Garder ma version
            </Button>
          )}
          <button
            type="button"
            disabled={act.busy}
            onClick={() => run(base, "DELETE")}
            className="min-h-8 text-xs font-medium text-slate-600 underline hover:text-slate-900 disabled:opacity-50"
          >
            {c.undoable ? "Annuler la correction" : "Retirer ce commentaire"}
          </button>
        </div>
      )}
      {act.error && <Alert tone="danger">{act.error}</Alert>}
    </div>
  );
}

/**
 * Under the analysis: a comment on all of it (« nous répondons seulement au lot 2 »), a point
 * it forgot, and the comments whose point is not on the screen.
 */
export function AnalysisComments({
  analysis,
  shown,
  onRun,
  busy,
  error,
  row,
}: {
  analysis: Analysis;
  /** The points on the screen: their comments are already under them. */
  shown: string[];
  /** Runs the whole analysis again with this comment; true once it is on its way. */
  onRun: (comment?: string) => Promise<boolean>;
  busy: boolean;
  error: string | null;
  /** In the calm page (ADR-106): a closed line, as the others. */
  row?: { open: boolean; onToggle: () => void };
}) {
  const ctx = useContext(CommentsContext);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const wait = useAction();
  if (!ctx) return null;
  const apart = commentsElsewhere(
    ctx.comments,
    [...shown, "watch_points"], // the last one: under « Signaler un oubli »
  );
  const corrected = ctx.comments.filter((c) => c.undoable);
  const after = followUp(ctx.comments);
  const again = relaunch(ctx.comments);
  const lots = analysis.data?.key_info.lots ?? [];
  const inside = (
    <>
      {row ? (
        <p className="text-slate-700">
          Touchez la ligne qui n&apos;est pas juste et dites pourquoi. Ici, ce
          qui vaut pour toute l&apos;analyse.
        </p>
      ) : (
        <p className="text-slate-700">
          <span className="font-semibold text-brand-navy">
            L&apos;analyse se trompe ?
          </span>{" "}
          Écrivez un commentaire à côté du point : l&apos;IA le relit et le
          corrige.
        </p>
      )}
      {after && <Alert tone={after.tone}>{after.text}</Alert>}
      {again && (
        <Alert tone="info">
          <p>
            {again} Relancez l&apos;analyse : tout le DCE est relu avec{" "}
            {ctx.comments.length > 1
              ? `vos ${ctx.comments.length} commentaires`
              : "votre commentaire"}
            , et vos corrections restent.
          </p>
          <div className="mt-2">
            <PaidButton
              action="dce_analysis"
              label="Relancer avec mes commentaires"
              variant="secondary"
              busy={busy}
              onClick={() => onRun()}
            />
          </div>
        </Alert>
      )}
      {analysis.memoir_started && corrected.length > 0 && (
        <Alert tone="warning">
          Les chapitres déjà rédigés ne changent pas tout seuls : régénérez ceux
          que votre correction touche.
        </Alert>
      )}
      <div className="flex flex-wrap items-center gap-x-2 gap-y-3 [&>div]:basis-full">
        <Button
          variant="secondary"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          <Icon name="comment" className="h-4 w-4" />
          Commenter toute l&apos;analyse
        </Button>
        <PointComment
          point="watch_points"
          label="ce que l'analyse n'a pas vu"
          button="Signaler un oubli"
        />
      </div>
      {open && (
        <div className="max-w-2xl space-y-2">
          {lots.length > 1 && (
            <div
              className="flex flex-wrap items-center gap-2"
              role="group"
              aria-label="Le lot auquel vous répondez"
            >
              <span className="text-slate-700">Vous répondez à un lot ?</span>
              {lots.map((l, i) => (
                <button
                  key={i}
                  type="button"
                  onClick={() => setText(lotSentence(l))}
                  className="min-h-9 rounded-full bg-white px-3 text-left font-medium text-slate-700 ring-1 ring-inset ring-slate-300 hover:bg-slate-50"
                >
                  {l.number ? `Lot ${l.number} : ${l.title}` : l.title}
                </button>
              ))}
            </div>
          )}
          <Textarea
            autoFocus
            rows={3}
            maxLength={1000}
            aria-label="Votre commentaire sur toute l'analyse"
            placeholder="Exemple : nous répondons seulement au lot 2, le nettoyage."
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <div className="flex flex-wrap items-start gap-2">
            <PaidButton
              action="dce_analysis"
              label="Refaire l'analyse"
              busy={busy}
              disabled={!text.trim()}
              onClick={async () => {
                if (await onRun(text)) setText("");
              }}
            />
            <Button
              variant="secondary"
              busy={wait.busy}
              disabled={busy || !text.trim()}
              onClick={async () => {
                const next = await wait.run(() =>
                  api<Analysis>(`/bids/${ctx.bidId}/analysis/comments`, {
                    method: "POST",
                    json: { point: WHOLE, text, later: true },
                  }),
                );
                if (!next) return;
                setText("");
                setOpen(false);
                ctx.onChange(next);
              }}
            >
              Noter pour plus tard
            </Button>
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Fermer
            </Button>
          </div>
          <p className="text-xs text-slate-500">
            Tout le DCE est relu avec tous vos commentaires : quelques minutes.
            Ce que vous avez déjà corrigé reste.
          </p>
          {(error ?? wait.error) && (
            <Alert tone="danger">{error ?? wait.error}</Alert>
          )}
        </div>
      )}
      {apart.length > 0 && (
        <div className="space-y-2">
          <p className="font-semibold text-slate-700">
            {row ? "Vos commentaires" : "Vos autres commentaires"}
          </p>
          {apart.map((c) => (
            <CommentCard key={c.id} comment={c} named />
          ))}
        </div>
      )}
    </>
  );
  if (row) {
    const line = commentsLine(ctx.comments);
    return (
      <CalmRow
        id="essentiel-commentaires"
        title="L'analyse se trompe ?"
        summary={line.summary}
        tag={line.tag && { label: line.tag.text, tone: line.tag.tone }}
        {...row}
      >
        <div className="space-y-3 text-sm">{inside}</div>
      </CalmRow>
    );
  }
  return (
    <section
      aria-label="Vos commentaires"
      className="space-y-3 rounded-lg bg-white p-4 text-sm ring-1 ring-slate-200"
    >
      {inside}
    </section>
  );
}
