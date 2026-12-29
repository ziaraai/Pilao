"use client";

import { useState } from "react";

import { CalmRow } from "@/components/dossier/calm-row";
import { SourceLink } from "@/components/dossier/source";
import { PaidButton } from "@/components/paid-button";
import { Alert, Badge, Button, Empty, Loading, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { CONFORMITY_STATUS } from "@/lib/labels";
import type { Conformity, ConformityItem, Memoir } from "@/lib/types";

/** Each requirement of the CCTP looked for in the memoir (US-4.3): one closed line. */
export function ConformityRowCard({
  memoir,
  readOnly,
  onChange,
  onRefresh,
  onChapter,
  open,
  onToggle,
}: {
  memoir: Memoir;
  readOnly: boolean;
  onChange: (m: Memoir) => void;
  onRefresh: () => void;
  onChapter: (id: string) => void;
  open: boolean;
  onToggle: () => void;
}) {
  const matrix = useApi<Conformity>(`/memoirs/${memoir.id}/conformity`);
  const rerun = useAction();
  const c = matrix.data;
  const canRun =
    !readOnly &&
    (memoir.status === "ready" || memoir.status === "exported") &&
    memoir.conformity_status !== "pending";
  const counted = c && c.items.length > 0 ? c.counts : null;
  const missing = counted?.missing ?? 0;
  const partial = counted?.partial ?? 0;
  return (
    <CalmRow
      id="bloc-conformite"
      title="Exigences du CCTP"
      summary={
        memoir.conformity_status === "pending"
          ? "Vérification en cours…"
          : counted
            ? "Pilao cherche chaque exigence dans votre mémoire"
            : "Pas encore vérifiées"
      }
      tag={
        missing
          ? {
              label: `${missing} absente${missing > 1 ? "s" : ""}`,
              tone: "danger",
            }
          : partial
            ? {
                label: `${partial} partielle${partial > 1 ? "s" : ""}`,
                tone: "warning",
              }
            : counted
              ? { label: "toutes traitées", tone: "ok" }
              : undefined
      }
      open={open}
      onToggle={onToggle}
    >
      <div className="mb-3 flex justify-end">
        {canRun && (
          <Button
            variant="secondary"
            busy={rerun.busy}
            onClick={async () => {
              const ok = await rerun.run(() =>
                api<Conformity>(`/memoirs/${memoir.id}/conformity`, {
                  method: "POST",
                }),
              );
              if (ok) onRefresh();
            }}
          >
            {memoir.conformity_status === "none"
              ? "Lancer la vérification"
              : "Relancer la vérification"}
          </Button>
        )}
      </div>
      <div className="space-y-3">
        <p className="text-sm text-slate-600">
          Chaque exigence du CCTP est cherchée dans le mémoire. « Couverte »
          exige une citation exacte du mémoire : sinon l&apos;exigence reste
          partielle.
        </p>
        {memoir.status === "generating" && (
          <p className="text-sm text-slate-600">
            La vérification démarre quand tous les chapitres sont rédigés.
          </p>
        )}
        {memoir.conformity_status === "pending" && (
          <p className="text-sm text-slate-600" aria-live="polite">
            Vérification en cours…
          </p>
        )}
        {memoir.conformity_status === "none" && memoir.status === "ready" && (
          <p className="text-sm text-slate-600">
            Un chapitre est en erreur : rédigez-le de nouveau, ou lancez la
            vérification sur le mémoire tel qu&apos;il est.
          </p>
        )}
        {(rerun.error || matrix.error) && (
          <Alert tone="danger">{rerun.error || matrix.error}</Alert>
        )}
        {c?.error && <Alert tone="warning">{c.error}</Alert>}
        {memoir.conformity_status === "stale" && (
          <Alert tone="warning">
            Le mémoire a été modifié depuis la vérification : relancez-la pour
            mettre la liste à jour.
          </Alert>
        )}
        {c && !["ready", "stale"].includes(c.status) && c.items.length > 0 && (
          <p className="text-xs text-slate-500">
            Résultats de la dernière vérification, avant les dernières
            modifications du mémoire.
          </p>
        )}
        {!c ? (
          matrix.loading && <Loading />
        ) : c.items.length === 0 ? (
          memoir.conformity_status === "ready" && (
            <Empty>Aucune exigence relevée dans le CCTP.</Empty>
          )
        ) : (
          <>
            <p className="flex flex-wrap gap-2">
              {(["missing", "partial", "covered"] as const).map((k) => (
                <Badge key={k} tone={CONFORMITY_STATUS[k].tone}>
                  {c.counts[k]} {CONFORMITY_STATUS[k].label.toLowerCase()}
                  {c.counts[k] > 1 ? "s" : ""}
                </Badge>
              ))}
            </p>
            <ul className="divide-y divide-slate-100">
              {c.items.map((item) => (
                <ConformityRow
                  key={item.requirement_ref}
                  item={item}
                  memoir={memoir}
                  readOnly={readOnly}
                  onChange={onChange}
                  onChapter={onChapter}
                />
              ))}
            </ul>
          </>
        )}
      </div>
    </CalmRow>
  );
}

function ConformityRow({
  item,
  memoir,
  readOnly,
  onChange,
  onChapter,
}: {
  item: ConformityItem;
  memoir: Memoir;
  readOnly: boolean;
  onChange: (m: Memoir) => void;
  onChapter: (id: string) => void;
}) {
  const [target, setTarget] = useState(
    item.target_section_id ?? memoir.sections[0]?.id ?? "",
  );
  const complete = useAction();
  const status = CONFORMITY_STATUS[item.status];
  const chapter = memoir.sections.find((s) => s.id === target);
  const chapterBusy =
    chapter?.status === "pending" || chapter?.status === "generating";
  return (
    <li className="space-y-1.5 py-3 text-sm">
      <p>
        <Badge tone={status.tone}>{status.label}</Badge>{" "}
        <span className="font-mono text-xs text-slate-600">
          {item.requirement_ref}
        </span>{" "}
        {item.requirement_text}
        <SourceLink source={item.source} />
      </p>
      {item.excerpt && (
        <blockquote className="border-l-2 border-slate-300 pl-3 text-slate-700">
          « {item.excerpt} »
          {item.section_id && (
            <>
              {" — "}
              <button
                type="button"
                onClick={() => item.section_id && onChapter(item.section_id)}
                className="text-left text-brand-navy underline"
              >
                {item.section_title}
              </button>
            </>
          )}
        </blockquote>
      )}
      {item.comment && <p className="text-slate-600">{item.comment}</p>}
      {item.method === "declared" && (
        <p className="text-xs text-slate-500">
          Statut déclaré par le chapitre, non vérifié par une citation.
        </p>
      )}
      {item.status !== "covered" && !readOnly && (
        <div className="flex flex-wrap items-center gap-2">
          {!item.target_section_id && (
            <>
              <label
                htmlFor={`target-${item.requirement_ref}`}
                className="sr-only"
              >
                Chapitre où traiter {item.requirement_ref}
              </label>
              <Select
                id={`target-${item.requirement_ref}`}
                value={target}
                className="w-auto py-1 text-xs"
                onChange={(e) => setTarget(e.target.value)}
              >
                {memoir.sections.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.title}
                  </option>
                ))}
              </Select>
            </>
          )}
          <PaidButton
            action="chapter_regeneration"
            label={`Compléter ce point${item.target_section_id && chapter ? ` (${chapter.title})` : ""}`}
            free={memoir.sections.find((s) => s.id === target)?.relaunch_free}
            variant="secondary"
            busy={complete.busy}
            disabled={!target || chapterBusy}
            onClick={async () => {
              const m = await complete.run(() =>
                api<Memoir>(`/memoir-sections/${target}/regenerate`, {
                  method: "POST",
                  json: {
                    instruction:
                      `Traitez explicitement et concrètement l'exigence ${item.requirement_ref} du CCTP : « ${item.requirement_text} ».` +
                      (item.comment
                        ? ` Constat de la vérification : ${item.comment}`
                        : ""),
                    add_requirement_refs: [item.requirement_ref],
                  },
                }),
              );
              if (m) onChange(m);
            }}
          />
          {complete.error && <Alert tone="danger">{complete.error}</Alert>}
        </div>
      )}
    </li>
  );
}
