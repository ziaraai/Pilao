"use client";

import { CalmRow } from "@/components/dossier/calm-row";
import { SourceLink } from "@/components/dossier/source";
import { PaidButton } from "@/components/paid-button";
import { Alert, Badge, Button, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import {
  KIND_LABEL,
  noticedLine,
  quoted,
  reviewLine,
  scoreLabel,
} from "@/lib/memoir-review";
import type {
  Memoir,
  MemoirPreparation,
  MemoirReview,
  ReviewFinding,
  ReviewScore,
} from "@/lib/types";

/** The memoir read as the buyer reads it, by someone who did not write it (ADR-108). */
export function ReviewRow({
  memoir,
  readOnly,
  open,
  onToggle,
  onChange,
  onRefresh,
  onChapter,
}: {
  memoir: Memoir;
  readOnly: boolean;
  open: boolean;
  onToggle: () => void;
  onChange: (m: Memoir) => void;
  onRefresh: () => void;
  onChapter: (id: string) => void;
}) {
  // a corrected passage leaves the list: read again whenever the text or the reading changes
  const text = memoir.sections.map((s) => s.revision).join("-");
  const review = useApi<MemoirReview>(
    `/memoirs/${memoir.id}/review?lu=${memoir.review_status}-${text}`,
  );
  const again = useAction();
  const { summary, tag } = reviewLine(
    memoir.review_status,
    review.data ?? null,
  );
  const canRun =
    !readOnly &&
    memoir.status !== "generating" &&
    ["none", "stale", "error"].includes(memoir.review_status);
  const { scores = [], findings = [] } = review.data ?? {};
  return (
    <CalmRow
      id="bloc-relecture"
      title="Relecture"
      summary={summary}
      tag={tag}
      open={open}
      onToggle={onToggle}
    >
      <div className="space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <p className="min-w-0 flex-1 basis-72 text-sm text-slate-600">
            Une seconde lecture, faite sans avoir écrit le texte. La note est un
            repère, pas celle de l&apos;acheteur.
          </p>
          {canRun && (
            <Button
              variant="secondary"
              busy={again.busy}
              onClick={async () => {
                const ok = await again.run(() =>
                  api<MemoirReview>(`/memoirs/${memoir.id}/review`, {
                    method: "POST",
                  }),
                );
                if (ok) onRefresh();
              }}
            >
              {memoir.review_status === "none"
                ? "Faire relire"
                : "Relire de nouveau"}
            </Button>
          )}
        </div>
        {(again.error || review.error) && (
          <Alert tone="danger">{again.error || review.error}</Alert>
        )}
        {review.data?.error && (
          <Alert tone="warning">{review.data.error}</Alert>
        )}
        {memoir.review_status === "pending" && (
          <p className="text-sm text-slate-600" aria-live="polite">
            Relecture en cours…
          </p>
        )}
        {memoir.review_status === "stale" && (
          <p className="text-sm text-slate-600">
            Le texte a changé depuis cette note.
          </p>
        )}
        {!review.data && review.loading && <Loading />}
        {scores.length > 0 && (
          <ul className="space-y-4">
            {scores.map((s) => (
              <Score key={s.criterion} score={s} onChapter={onChapter} />
            ))}
          </ul>
        )}
        {findings.length > 0 && (
          <div>
            <h4 className="font-semibold text-brand-navy">À corriger</h4>
            <ul className="mt-1 divide-y divide-slate-200">
              {findings.map((f, i) => (
                <Finding
                  key={`${f.kind}-${i}-${f.text}`}
                  finding={f}
                  memoir={memoir}
                  readOnly={readOnly}
                  onChange={onChange}
                  onChapter={onChapter}
                />
              ))}
            </ul>
          </div>
        )}
      </div>
    </CalmRow>
  );
}

function Score({
  score,
  onChapter,
}: {
  score: ReviewScore;
  onChapter: (id: string) => void;
}) {
  return (
    <li className="text-sm">
      <div className="flex items-baseline justify-between gap-4">
        <span className="font-medium text-brand-navy">{score.criterion}</span>
        <span className="shrink-0 font-semibold text-brand-navy tabular-nums">
          {scoreLabel(score.score)}
        </span>
      </div>
      {score.score !== null && (
        <div
          aria-hidden
          className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-slate-200"
        >
          <div
            className="h-full rounded-full bg-brand-navy"
            style={{ width: `${score.score * 10}%` }}
          />
        </div>
      )}
      <p className="mt-1.5 text-slate-700">
        {score.why}
        {score.section_id && (
          <>
            {" "}
            <button
              type="button"
              onClick={() => onChapter(score.section_id as string)}
              className="font-medium text-brand-navy underline"
            >
              Voir le chapitre
            </button>
          </>
        )}
      </p>
      {score.improve && (
        <p className="mt-0.5 text-slate-700">
          <span className="font-semibold">Pour faire mieux :</span>{" "}
          {score.improve}
        </p>
      )}
    </li>
  );
}

function Finding({
  finding,
  memoir,
  readOnly,
  onChange,
  onChapter,
}: {
  finding: ReviewFinding;
  memoir: Memoir;
  readOnly: boolean;
  onChange: (m: Memoir) => void;
  onChapter: (id: string) => void;
}) {
  const send = useAction();
  return (
    <li className="space-y-2 py-4 text-sm">
      <p className="text-slate-800">
        <Badge tone="warning">{KIND_LABEL[finding.kind]}</Badge> {finding.text}
      </p>
      <ul className="space-y-2">
        {finding.quotes.map((q) => {
          const section = memoir.sections.find((s) => s.id === q.section_id);
          const working =
            section?.comments.some(
              (c) => c.status === "working" && c.place === q.place,
            ) ?? false;
          return (
            <li
              key={`${q.section_id}-${q.place}-${q.text}`}
              className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-lg bg-slate-50 px-3 py-2"
            >
              <p className="min-w-0 flex-1 basis-64 text-slate-700">
                {quoted(q.text)}{" "}
                <button
                  type="button"
                  onClick={() => onChapter(q.section_id)}
                  className="text-left font-medium text-brand-navy underline"
                >
                  {q.section_title}
                </button>
              </p>
              {!readOnly &&
                (working ? (
                  <span className="text-slate-600" aria-live="polite">
                    Correction en cours…
                  </span>
                ) : (
                  <PaidButton
                    action="passage_change"
                    label="Corriger ici"
                    aria-label={`Corriger ce passage : ${quoted(q.text)}`}
                    variant="secondary"
                    busy={send.busy}
                    onClick={async () => {
                      const m = await send.run(() =>
                        api<Memoir>(
                          `/memoir-sections/${q.section_id}/comments`,
                          {
                            method: "POST",
                            json: {
                              text: finding.fix,
                              passage: q.passage,
                              place: q.place,
                            },
                          },
                        ),
                      );
                      if (m) onChange(m);
                    }}
                  />
                ))}
            </li>
          );
        })}
      </ul>
      {finding.fix && (
        <p className="text-slate-700">
          <span className="font-semibold">Ce qui sera demandé :</span>{" "}
          {finding.fix}
        </p>
      )}
      {send.error && <Alert tone="danger">{send.error}</Alert>}
    </li>
  );
}

// ---------- what Pilao noticed before writing --------------------------------------------

const DO_WITH_IT: {
  action: MemoirPreparation["crossings"][number]["action"];
  title: string;
}[] = [
  { action: "ask", title: "À demander à l'acheteur" },
  { action: "price", title: "À prévoir dans votre prix" },
  { action: "say", title: "Déjà traité dans le mémoire" },
];
const HOLDS: Record<
  MemoirPreparation["commitments"][number]["state"],
  string | null
> = {
  held: null,
  to_confirm: "à confirmer",
  to_complete: "à compléter",
};

/** The pieces of the DCE compared with one another: what does not agree, with its pages. */
export function NoticedRow({
  memoir,
  open,
  onToggle,
}: {
  memoir: Memoir;
  open: boolean;
  onToggle: () => void;
}) {
  const prep = useApi<MemoirPreparation>(`/memoirs/${memoir.id}/preparation`);
  const held = prep.data;
  // a memoir written before Pilao prepared them has nothing to show here
  if (!held || (!held.crossings.length && !held.commitments.length))
    return null;
  return (
    <CalmRow
      id="bloc-preparation"
      title="Ce que Pilao a remarqué dans le DCE"
      summary="Ce qui ne concorde pas d'une pièce à l'autre, et vos engagements"
      tag={noticedLine(held)}
      open={open}
      onToggle={onToggle}
    >
      <div className="space-y-5 text-sm">
        {DO_WITH_IT.map(({ action, title }) => {
          const points = held.crossings.filter((c) => c.action === action);
          if (!points.length) return null;
          return (
            <section key={action}>
              <h4 className="font-semibold text-brand-navy">{title}</h4>
              <ul className="mt-1 divide-y divide-slate-200">
                {points.map((p) => (
                  <li key={`${p.subject}-${p.text}`} className="space-y-1 py-3">
                    <p className="font-medium text-slate-900">{p.text}</p>
                    {p.facts.map((f) => (
                      <p key={f.text} className="text-slate-700">
                        {f.text}
                        {f.file && f.dce_file_id ? (
                          <SourceLink
                            source={{
                              file: f.file,
                              page: f.page,
                              dce_file_id: f.dce_file_id,
                            }}
                          />
                        ) : (
                          f.file &&
                          ` (${f.file.split("/").pop()}${f.page ? ` p. ${f.page}` : ""})`
                        )}
                      </p>
                    ))}
                    {p.consequence && (
                      <p className="text-slate-600">{p.consequence}</p>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
        {held.commitments.length > 0 && (
          <section>
            <h4 className="font-semibold text-brand-navy">
              Vos engagements dans ce mémoire
            </h4>
            <ul className="mt-1 divide-y divide-slate-200">
              {held.commitments.map((c) => (
                <li key={c.text} className="py-2.5">
                  <p className="text-slate-900">
                    {c.text}
                    {HOLDS[c.state] && (
                      <span className="ml-2 font-semibold text-amber-900">
                        {HOLDS[c.state]}
                      </span>
                    )}
                  </p>
                  {c.check && (
                    <p className="text-slate-600">
                      Comment l&apos;acheteur le vérifie : {c.check}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </CalmRow>
  );
}
