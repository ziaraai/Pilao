"use client";

import { useRef, useState } from "react";

import { CalmRow } from "@/components/dossier/calm-row";
import {
  ChapterComments,
  PassagePanel,
  Passages,
} from "@/components/dossier/passages";
import { Icon } from "@/components/icon";
import { Markdown } from "@/components/markdown";
import type { Notify } from "@/components/notice";
import { PaidButton } from "@/components/paid-button";
import {
  Alert,
  Badge,
  Button,
  Field,
  Spinner,
  Textarea,
} from "@/components/ui";
import { api } from "@/lib/api";
import {
  type ChapterState,
  numbered,
  pointsOf,
  stateOf,
  summaryOf,
} from "@/lib/chapters";
import { applyTool, type Tool, TOOLS } from "@/lib/editor";
import { formatDateTime } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { chapterBody } from "@/lib/markdown";
import type { NoteTone } from "@/lib/notes";
import type {
  Memoir,
  MemoirSection as Chapter,
  Revision,
  ToFillTable,
} from "@/lib/types";

const MARKS: Record<ChapterState, "plain" | "see" | "bad" | "ok"> = {
  writing: "plain",
  written: "plain",
  changed: "plain",
  points: "see",
  failed: "bad",
  read: "ok",
};

function tagOf(
  section: Chapter,
  state: ChapterState,
): { label: string; tone: NoteTone } | undefined {
  if (state === "points")
    return { label: `${pointsOf(section).length} à voir`, tone: "warning" };
  if (state === "failed") return { label: "à refaire", tone: "danger" };
  if (state === "changed") return { label: "changé", tone: "ok" };
  if (state === "read") return { label: "relu", tone: "neutral" };
  if (section.status === "generating")
    return { label: "en cours", tone: "neutral" };
  return undefined;
}

/** One chapter of the memoir (ADR-106): a line; open, its text and nothing else around. */
export function ChapterRow({
  bidId,
  section,
  index,
  sections,
  table,
  textOf,
  assisted,
  readOnly,
  open,
  last,
  onToggle,
  onRead,
  onChange,
  notify,
}: {
  bidId: string;
  section: Chapter;
  index: number;
  sections: Chapter[];
  table: ToFillTable | undefined;
  /** The words of each requirement of the CCTP. */
  textOf: Record<string, string>;
  assisted: boolean;
  /** An earlier version of the memoir: read, not changed. */
  readOnly: boolean;
  open: boolean;
  /** Nothing is left to read after it. */
  last: boolean;
  onToggle: () => void;
  /** « C'est bon »: read; the next one opens. */
  onRead: (m: Memoir) => void;
  onChange: (m: Memoir) => void;
  notify: Notify;
}) {
  const [editing, setEditing] = useState(false);
  const read = useAction();
  const state = readOnly ? "written" : stateOf(section);
  const busy = state === "writing";
  const { mark, name } = numbered(section.title, index);

  async function done() {
    const next = await read.run(() =>
      api<Memoir>(`/memoir-sections/${section.id}/read`, {
        json: { revision: section.revision },
      }),
    );
    if (next) onRead(next);
  }

  return (
    <CalmRow
      id={`chapter-${section.id}`}
      title={name}
      summary={summaryOf(section)}
      mark={{
        tone: MARKS[state],
        content:
          section.status === "generating" ? (
            <Spinner />
          ) : state === "read" ? (
            <Icon name="check" className="h-4 w-4" />
          ) : (
            mark
          ),
      }}
      tag={tagOf(section, state)}
      open={open}
      busy={busy}
      onToggle={onToggle}
    >
      {section.error && (
        <div className="mb-3">
          <Alert tone={section.status === "error" ? "danger" : "info"}>
            {section.error}
          </Alert>
        </div>
      )}
      {editing ? (
        <ChapterEditor
          section={section}
          onCancel={() => setEditing(false)}
          onSaved={(m) => {
            setEditing(false);
            onChange(m);
          }}
        />
      ) : !section.content_md ? (
        <p className="text-sm text-slate-600">
          {busy
            ? "Pilao l'écrit. Il s'affichera ici tout seul."
            : "Ce chapitre n'est pas encore écrit."}
        </p>
      ) : busy || readOnly ? (
        <Markdown source={chapterBody(section.content_md)} />
      ) : (
        <Passages
          bidId={bidId}
          section={section}
          sections={sections}
          table={table}
          assisted={assisted}
          onChange={onChange}
          notify={notify}
        />
      )}
      {!busy && !editing && !readOnly && (
        <>
          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-200 pt-4">
            {section.content_md && (
              <Button busy={read.busy} onClick={() => void done()}>
                {last ? "C'est bon" : "C'est bon, chapitre suivant"}
              </Button>
            )}
            <Button variant="secondary" onClick={() => setEditing(true)}>
              Écrire moi-même
            </Button>
          </div>
          {read.error && (
            <div className="mt-2">
              <Alert tone="danger">{read.error}</Alert>
            </div>
          )}
          <More
            section={section}
            textOf={textOf}
            assisted={assisted}
            failed={state === "failed"}
            onChange={onChange}
          />
        </>
      )}
    </CalmRow>
  );
}

/** What one needs once in a while: where the chapter comes from, its versions, a new draft. */
function More({
  section,
  textOf,
  assisted,
  failed,
  onChange,
}: {
  section: Chapter;
  textOf: Record<string, string>;
  assisted: boolean;
  /** Nothing was drafted: drafting it again is the thing to do. */
  failed: boolean;
  onChange: (m: Memoir) => void;
}) {
  const [asking, setAsking] = useState(false);
  const length = section.flags.find((f) => f.type === "length");
  const promises = section.flags.filter(
    (f) => f.type === "commitment" && !f.key,
  );
  return (
    <details open={failed} className="group/more mt-3">
      <summary className="inline-flex min-h-10 cursor-pointer items-center gap-1 text-sm font-medium text-slate-600 hover:text-brand-navy focus-visible:outline-2 focus-visible:outline-brand-navy">
        <Icon
          name="chevron"
          className="h-4 w-4 motion-safe:transition-transform group-open/more:rotate-90"
        />
        Plus sur ce chapitre
      </summary>
      <div className="mt-2 space-y-3 text-sm text-slate-700">
        {(section.criterion_ref || section.edited_by_user) && (
          <p>
            {[
              section.criterion_ref && `Critère : ${section.criterion_ref}.`,
              section.edited_by_user && "Vous avez modifié ce chapitre.",
            ]
              .filter(Boolean)
              .join(" ")}
          </p>
        )}
        {length && <p>Longueur : {length.text}</p>}
        {promises.length > 0 && (
          <div>
            <p className="font-medium">Ce que vous promettez ici</p>
            <ul className="ml-4 list-disc">
              {promises.map((f, i) => (
                <li key={i}>{f.text}</li>
              ))}
            </ul>
          </div>
        )}
        {section.requirement_refs.length > 0 && (
          <div>
            <p className="font-medium">Exigences du CCTP traitées ici</p>
            <ul className="mt-1 space-y-1">
              {section.requirement_refs.map((ref) => (
                <li key={ref} className="flex gap-2">
                  <span aria-hidden className="w-4 shrink-0 text-emerald-700">
                    {section.covered_refs.includes(ref) ? "✓" : ""}
                  </span>
                  <span>
                    <span className="font-mono text-xs text-slate-500">
                      {ref}
                    </span>{" "}
                    {textOf[ref]}
                    {section.covered_refs.includes(ref) && (
                      <span className="sr-only"> (traitée)</span>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {section.sources.length > 0 && (
          <div>
            <p className="font-medium">Repris de vos documents</p>
            <ul className="ml-4 list-disc">
              {section.sources.map((src) => (
                <li key={src.chunk_id}>
                  {src.document}
                  {src.page ? `, p. ${src.page}` : ""}
                  {src.used_for ? ` : ${src.used_for}` : ""}
                </li>
              ))}
            </ul>
          </div>
        )}
        {!assisted &&
          section.content_md &&
          (asking ? (
            <PassagePanel
              section={section}
              passage={null}
              onClose={() => setAsking(false)}
              onChange={(m) => {
                setAsking(false);
                onChange(m);
              }}
            />
          ) : (
            <Button variant="secondary" onClick={() => setAsking(true)}>
              Dire ce qu&apos;il faut changer dans ce chapitre
            </Button>
          ))}
        <ChapterComments comments={section.comments} onChange={onChange} />
        <Regenerate section={section} open={failed} onChange={onChange} />
        {section.revision > 0 && (
          <History
            key={section.revision}
            section={section}
            onChange={onChange}
          />
        )}
      </div>
    </details>
  );
}

/** US-4.4 CA1: a simple editor (toolbar + preview). The title stays the planned one. */
function ChapterEditor({
  section,
  onSaved,
  onCancel,
}: {
  section: Chapter;
  onSaved: (m: Memoir) => void;
  onCancel: () => void;
}) {
  const [body, setBody] = useState(() => chapterBody(section.content_md ?? ""));
  const area = useRef<HTMLTextAreaElement>(null);
  const save = useAction();
  const id = `editor-${section.id}`;

  function use(tool: Tool) {
    const el = area.current;
    if (!el) return;
    const { text, from, to } = applyTool(
      tool,
      body,
      el.selectionStart,
      el.selectionEnd,
    );
    setBody(text);
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(from, to);
    });
  }

  return (
    <div className="space-y-2">
      <div
        role="toolbar"
        aria-label="Mise en forme"
        aria-controls={id}
        className="flex flex-wrap gap-1"
      >
        {TOOLS.map((tool) => (
          <Button
            key={tool.label}
            variant="ghost"
            title={tool.title}
            aria-label={tool.title}
            className="px-2 py-1 text-xs ring-1 ring-slate-200"
            onMouseDown={(e) => e.preventDefault()} // keep the selection in the text
            onClick={() => use(tool)}
          >
            {tool.label}
          </Button>
        ))}
      </div>
      <div className="grid gap-3 @[45rem]/page:grid-cols-2">
        <div>
          <label htmlFor={id} className="sr-only">
            Texte du chapitre {section.title}
          </label>
          <Textarea
            id={id}
            ref={area}
            rows={18}
            value={body}
            maxLength={60000}
            className="font-mono text-sm"
            onChange={(e) => setBody(e.target.value)}
            onKeyDown={(e) => {
              if (!(e.ctrlKey || e.metaKey)) return;
              const tool =
                e.key === "b" ? TOOLS[0] : e.key === "i" ? TOOLS[1] : null;
              if (tool) {
                e.preventDefault();
                use(tool);
              }
            }}
          />
        </div>
        <div
          aria-label="Aperçu"
          className="max-h-[30rem] overflow-y-auto rounded-md bg-slate-50 p-3 ring-1 ring-slate-200"
        >
          <Markdown source={`## ${section.title}\n\n${body}`} />
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          busy={save.busy}
          disabled={!body.trim()}
          onClick={async () => {
            const m = await save.run(() =>
              api<Memoir>(`/memoir-sections/${section.id}`, {
                method: "PUT",
                json: { body_md: body, base_revision: section.revision },
              }),
            );
            if (m) onSaved(m);
          }}
        >
          Enregistrer
        </Button>
        <Button variant="ghost" onClick={onCancel}>
          Annuler
        </Button>
      </div>
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <p className="text-xs text-slate-500">
        Chaque enregistrement crée une version : l&apos;historique garde les
        précédentes.
      </p>
    </div>
  );
}

function Regenerate({
  section,
  open,
  onChange,
}: {
  section: Chapter;
  open: boolean;
  onChange: (m: Memoir) => void;
}) {
  const [instruction, setInstruction] = useState("");
  const regenerate = useAction();
  return (
    <details open={open} className="text-sm">
      <summary className="cursor-pointer font-medium text-brand-navy">
        Rédiger de nouveau ce chapitre
      </summary>
      <div className="mt-2 space-y-2">
        <Field
          label="Consigne (facultatif)"
          htmlFor={`instruction-${section.id}`}
        >
          <Textarea
            id={`instruction-${section.id}`}
            rows={2}
            maxLength={2000}
            value={instruction}
            placeholder="Ex. : plus concis, insister sur la sécurité des agents…"
            onChange={(e) => setInstruction(e.target.value)}
          />
        </Field>
        <PaidButton
          action="chapter_regeneration"
          label="Rédiger de nouveau"
          free={section.relaunch_free}
          variant="secondary"
          busy={regenerate.busy}
          onClick={async () => {
            const m = await regenerate.run(() =>
              api<Memoir>(`/memoir-sections/${section.id}/regenerate`, {
                method: "POST",
                json: { instruction: instruction || null },
              }),
            );
            if (m) {
              setInstruction("");
              onChange(m);
            }
          }}
        />
        <p className="text-xs text-slate-500">
          La version actuelle reste dans l&apos;historique.
        </p>
        {regenerate.error && <Alert tone="danger">{regenerate.error}</Alert>}
      </div>
    </details>
  );
}

function originLabel(r: Revision): string {
  if (r.origin === "generated") {
    if (r.instruction?.startsWith("Commentaire :"))
      return "Corrigée d'après votre commentaire";
    return r.instruction ? "Régénérée par Pilao" : "Rédigée par Pilao";
  }
  const who = r.author ?? "un utilisateur supprimé";
  if (r.instruction?.startsWith("Annulé :"))
    return `Correction annulée par ${who}`;
  return r.origin === "edited" ? `Modifiée par ${who}` : `Restaurée par ${who}`;
}

/** US-4.4 CA4: every version of the chapter, which can be read and restored. */
function History({
  section,
  onChange,
}: {
  section: Chapter;
  onChange: (m: Memoir) => void;
}) {
  const [open, setOpen] = useState(false);
  const [shown, setShown] = useState<string | null>(null);
  const list = useApi<Revision[]>(
    open ? `/memoir-sections/${section.id}/revisions` : null,
  );
  const restore = useAction();
  return (
    <details
      className="text-sm"
      onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}
    >
      <summary className="cursor-pointer font-medium text-brand-navy">
        Historique ({section.revision} version{section.revision > 1 ? "s" : ""})
      </summary>
      {list.error && <Alert tone="danger">{list.error}</Alert>}
      {restore.error && <Alert tone="danger">{restore.error}</Alert>}
      <ol className="mt-2 divide-y divide-slate-100">
        {list.data?.map((r) => (
          <li key={r.id} className="space-y-1 py-2">
            <p className="flex flex-wrap items-center gap-2">
              <span className="font-medium">Version {r.revision}</span>
              <span className="text-slate-600">
                {originLabel(r)}, {formatDateTime(r.created_at)} · {r.words}{" "}
                mots
              </span>
              {r.revision === section.revision && (
                <Badge tone="ok">actuelle</Badge>
              )}
            </p>
            {r.instruction && (
              <p className="text-xs text-slate-500">
                {/^(Commentaire|Annulé) :/.test(r.instruction)
                  ? r.instruction
                  : `Consigne : ${r.instruction}`}
              </p>
            )}
            <div className="flex gap-2">
              <Button
                variant="ghost"
                className="px-2 py-1 text-xs"
                aria-expanded={shown === r.id}
                onClick={() => setShown(shown === r.id ? null : r.id)}
              >
                {shown === r.id ? "Masquer" : "Voir"}
              </Button>
              {r.revision !== section.revision && (
                <Button
                  variant="secondary"
                  className="px-2 py-1 text-xs"
                  busy={restore.busy}
                  onClick={async () => {
                    const m = await restore.run(() =>
                      api<Memoir>(
                        `/memoir-sections/${section.id}/revisions/${r.id}/restore`,
                        {
                          method: "POST",
                          json: { base_revision: section.revision },
                        },
                      ),
                    );
                    if (m) onChange(m);
                  }}
                >
                  Restaurer cette version
                </Button>
              )}
            </div>
            {shown === r.id && (
              <div className="rounded-md bg-slate-50 p-3 ring-1 ring-slate-200">
                <Markdown source={r.content_md} />
              </div>
            )}
          </li>
        ))}
      </ol>
    </details>
  );
}
