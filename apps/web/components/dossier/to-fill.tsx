"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";

import { AskSomeone } from "@/components/ask-someone";
import { AddToProfileDialog } from "@/components/dossier/missing-dialog";
import { SourceLink, SourceViewer } from "@/components/dossier/source";
import {
  ThemeTabs,
  themePanel,
  themeTab,
} from "@/components/dossier/to-fill-tabs";
import {
  Alert,
  Button,
  buttonClass,
  Card,
  Empty,
  Input,
  Loading,
  Textarea,
} from "@/components/ui";
import { api } from "@/lib/api";
import { shortTitle, TO_FILL, type TabId } from "@/lib/dossier";
import { useAction, useApi } from "@/lib/hooks";
import {
  type Drawer,
  KIND_META,
  answerExample,
  answersHere,
  chaptersLabel,
  documentsLabel,
  fillMessage,
} from "@/lib/missing";
import {
  asksToKeep,
  countsOf,
  isPerson,
  isPromise,
  leftText,
  nextTheme,
  openTheme,
  proposalText,
  shownThemes,
  STATES,
  toAccept,
  whereText,
} from "@/lib/to-fill";
import type {
  ToFillChange,
  ToFillRow,
  ToFillState,
  ToFillTable,
  ToFillTheme,
} from "@/lib/types";
import { announceWritten } from "@/lib/written";

const running = (r: ToFillRow) =>
  r.fill?.status === "pending" || r.fill?.status === "running";
const underWay = (t: ToFillTable) => t.memoir_busy || t.rows.some(running);

const TONE: Record<ToFillState, string> = {
  ok: "bg-emerald-50 text-emerald-900",
  todo: "bg-amber-50 text-amber-900",
  ask: "bg-sky-50 text-sky-900",
};
const link =
  "text-sm text-sky-800 underline disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-brand-navy";

type Open = (step: TabId, anchor?: string) => void;
/** Sends an answer, then shows the table it gives back. */
type Send = (path: string, json: object, key: string) => Promise<void>;

/**
 * The step « À remplir » (ADR-100): one table for the whole dossier, a tab for each theme. What
 * Pilao has, with its origin; what is missing, answered here once; the promises to accept. An
 * answer is kept for the next tenders only on a « Oui ».
 */
export function ToFillStep({ bidId, onOpen }: { bidId: string; onOpen: Open }) {
  const table = useApi<ToFillTable>(`/bids/${bidId}/to-fill`, underWay);
  const [filter, setFilter] = useState<ToFillState | null>(null);
  const [chosen, setChosen] = useState<ToFillTheme | null>(null);
  const [touched, setTouched] = useState<ReadonlySet<string>>(new Set());
  const [left, setLeft] = useState<string[]>([]);
  const [asked, setAsked] = useState(false); // someone filled the Word: nothing may be left
  const accept = useAction();
  const data = table.data;

  // a completion or a drafting ended by itself: the rest of the page is read again
  const busy = !!data && underWay(data);
  const wasBusy = useRef(false);
  useEffect(() => {
    if (wasBusy.current && !busy) announceWritten();
    wasBusy.current = busy;
  }, [busy]);

  if (!data)
    return table.error ? (
      <Alert tone="danger">{table.error}</Alert>
    ) : (
      <Loading />
    );
  const counts = countsOf(data.rows);
  const all = toAccept(data.rows);
  const notice = leftText(left);
  const themes = shownThemes(data.rows, filter, touched);
  const tab = openTheme(themes, chosen);
  // kept once shown: the last answer of a tab must not open another one under the hand
  if (tab && tab.theme !== chosen) setChosen(tab.theme);
  const next = tab && nextTheme(themes, tab.theme);

  function show(change: ToFillChange, keys: string[]) {
    const before = new Set(data?.rows.map((r) => r.key));
    table.setData(change.table);
    setLeft(change.left);
    setTouched(
      (now) =>
        new Set([
          ...now,
          ...keys,
          // a promise written another way is another line
          ...change.table.rows.map((r) => r.key).filter((k) => !before.has(k)),
        ]),
    );
    announceWritten(); // the memoir, the documents and the steps hold the answer
  }

  /** From the foot of a tab to the top of the next one. */
  function goOn(theme: ToFillTheme) {
    setChosen(theme);
    requestAnimationFrame(() => {
      const to = document.getElementById(themeTab(theme));
      to?.focus({ preventScroll: true });
      to?.scrollIntoView({ block: "start", behavior: "smooth" });
    });
  }

  const send: Send = async (path, json, key) =>
    show(await api<ToFillChange>(`/bids/${bidId}/to-fill/${path}`, { json }), [
      key,
    ]);

  return (
    <SourceViewer>
      <Card id={TO_FILL} title="À remplir" color="brand" flush>
        {data.rows.length === 0 ? (
          <div className="p-5">
            <Empty>Disponible quand l&apos;analyse du DCE est prête.</Empty>
          </div>
        ) : (
          <>
            <div className="space-y-3 px-5 py-4">
              <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
                <p className="min-w-0 flex-1 basis-72 text-sm text-slate-700">
                  Répondez une seule fois : Pilao écrit la réponse dans le
                  mémoire et dans les documents qui la demandent.
                </p>
                {(counts.todo > 0 || asked) && (
                  <AskSomeone
                    path={`/bids/${bidId}/to-fill/word`}
                    dossier
                    onSaved={() => {
                      setAsked(true); // the window says what it saved
                      table.reload();
                      announceWritten();
                    }}
                  />
                )}
              </div>
              <div className="grid grid-cols-3 gap-2">
                {(Object.keys(STATES) as ToFillState[]).map((state) => (
                  <button
                    key={state}
                    type="button"
                    aria-pressed={filter === state}
                    onClick={() => {
                      setFilter(filter === state ? null : state);
                      setTouched(new Set());
                    }}
                    className={`rounded-md px-3 py-2 text-left text-xs leading-tight focus-visible:outline-2 focus-visible:outline-brand-navy @2xl/page:text-sm ${TONE[state]} ${
                      filter === state
                        ? "ring-2 ring-brand-navy"
                        : "hover:brightness-95"
                    }`}
                  >
                    <span className="block text-2xl font-bold tabular-nums">
                      {counts[state]}
                    </span>
                    {STATES[state]}
                  </button>
                ))}
              </div>
              {data.memoir_busy && (
                <Alert tone="info">
                  Pilao rédige le mémoire. Vous pouvez répondre : vos réponses
                  sont gardées.
                </Alert>
              )}
              {notice && <Alert tone="warning">{notice}</Alert>}
              {accept.error && <Alert tone="danger">{accept.error}</Alert>}
            </div>
            {tab && (
              <>
                <ThemeTabs
                  themes={themes}
                  current={tab.theme}
                  onSelect={setChosen}
                />
                <div
                  role="tabpanel"
                  id={themePanel(tab.theme)}
                  aria-labelledby={themeTab(tab.theme)}
                  className="border-t border-slate-300"
                >
                  {tab.theme === "commitments" && all.length > 0 && (
                    <div className="border-b border-slate-200 px-5 py-3">
                      <Button
                        variant="secondary"
                        busy={accept.busy}
                        onClick={() =>
                          void accept.run(async () =>
                            show(
                              await api<ToFillChange>(
                                `/bids/${bidId}/to-fill/accept`,
                                { json: { keys: all } },
                              ),
                              all,
                            ),
                          )
                        }
                      >
                        J&apos;accepte les {all.length} engagements
                      </Button>
                    </div>
                  )}
                  <ul
                    key={tab.theme}
                    aria-label={tab.title}
                    className="divide-y divide-slate-200"
                  >
                    {tab.rows.map((row) => (
                      <Row
                        key={row.key}
                        bidId={bidId}
                        row={row}
                        memoirBusy={data.memoir_busy}
                        onSend={send}
                        onOpen={onOpen}
                        onReload={() => {
                          table.reload();
                          announceWritten();
                        }}
                      />
                    ))}
                  </ul>
                  {next && (
                    <div className="border-t border-slate-200 px-5 py-4">
                      <Button
                        variant="secondary"
                        onClick={() => goOn(next.theme)}
                      >
                        Suite : {next.title}, {next.left} à faire
                      </Button>
                    </div>
                  )}
                </div>
              </>
            )}
            {filter && counts[filter] === 0 && touched.size === 0 && (
              <p className="border-t border-slate-200 px-5 py-4 text-sm text-slate-600">
                Rien dans cette liste.
              </p>
            )}
          </>
        )}
      </Card>
    </SourceViewer>
  );
}

function Row({
  bidId,
  row,
  memoirBusy,
  onSend,
  onOpen,
  onReload,
}: {
  bidId: string;
  row: ToFillRow;
  memoirBusy: boolean;
  onSend: Send;
  onOpen: Open;
  onReload: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState<Drawer | null>(null);
  const [saved, setSaved] = useState(false); // the hand goes on to the next question
  const act = useAction();

  async function send(path: string, json: object) {
    const done = await act.run(async () => {
      await onSend(path, json, row.key);
      return true;
    });
    if (!done) return;
    setEditing(false);
    setSaved(true);
  }

  /** What the memoir asks there: the sentence taken out, or completed from the profile. */
  async function sentences(path: "remove" | "fill") {
    await act.run(async () => {
      for (const key of row.markers)
        await api(`/bids/${bidId}/missing/${path}`, { json: { key } });
    });
    onReload();
  }

  const inWords = row.form === "words";
  const answering = editing || (row.state === "todo" && inWords);
  const wait = fillMessage(row.fill);
  let side: React.ReactNode;
  if (answering)
    side = (
      <AnswerForm
        row={row}
        busy={act.busy || running(row)}
        editing={editing}
        onSave={(answer) => void send("answer", { key: row.key, answer })}
        onCancel={() => setEditing(false)}
      />
    );
  else if (asksToKeep(row))
    side = (
      <KeepQuestion
        row={row}
        busy={act.busy}
        focus={saved}
        onKeep={(json) => void send("keep", { key: row.key, ...json })}
      />
    );
  else if (row.state === "ok")
    side = (
      <>
        <Value row={row} />
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="text-xs text-slate-600">{whereText(row)}</span>
          {inWords && (
            <button
              type="button"
              className={link}
              autoFocus={saved}
              onClick={() => setEditing(true)}
            >
              Changer
              <span className="sr-only"> : {row.label}</span>
            </button>
          )}
          {!inWords && <ChangeLink row={row} />}
        </div>
      </>
    );
  else if (row.state === "ask")
    side = (
      <Proposal
        key={row.value} // the profile changed meanwhile: its new words are proposed
        row={row}
        busy={act.busy}
        waits={memoirBusy && !isPromise(row)}
        onAccept={() => void send("accept", { keys: [row.key] })}
        onAnswer={(answer) => void send("answer", { key: row.key, answer })}
      />
    );
  else
    side = (
      <>
        {row.value && <Value row={row} />}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          {row.form === "vault" ? (
            <Link href="/coffre-fort" className={buttonClass("secondary")}>
              Déposer l&apos;attestation
            </Link>
          ) : (
            <Button
              variant="secondary"
              onClick={() => setAdding(row.form as Drawer)}
            >
              {KIND_META[row.form as Drawer].button}
            </Button>
          )}
          {row.change && row.form !== "vault" && <ChangeLink row={row} />}
        </div>
      </>
    );

  return (
    <li
      aria-label={row.label}
      className="grid gap-x-6 gap-y-2 px-5 py-4 @2xl/page:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]"
    >
      <div className="min-w-0 space-y-1">
        <p className="text-sm font-semibold text-slate-900 first-letter:uppercase">
          {row.label}
        </p>
        {row.state !== "ok" && <About row={row} onOpen={onOpen} />}
        {row.warning && (
          <p className="text-xs font-medium text-red-800">{row.warning}</p>
        )}
      </div>
      <div className="min-w-0 space-y-2">
        {side}
        {wait && (
          <p role="status" className="text-xs text-amber-800">
            {wait}
          </p>
        )}
        {row.state === "todo" && row.markers.length > 0 && !memoirBusy && (
          <SentenceLinks
            row={row}
            busy={act.busy || running(row)}
            onAdd={setAdding}
            onRemove={() => void sentences("remove")}
          />
        )}
        {act.error && <Alert tone="danger">{act.error}</Alert>}
      </div>
      {adding && (
        <AddToProfileDialog
          kind={adding}
          markerText={adding === row.kind ? row.label : null}
          onClose={() => setAdding(null)}
          onSaved={() => {
            setAdding(null);
            if (adding === row.kind) void sentences("fill");
            else onReload();
          }}
        />
      )}
    </li>
  );
}

/** Why it is asked, and by whom: the help, the sentence of the DCE, the chapters. */
function About({ row, onOpen }: { row: ToFillRow; onOpen: Open }) {
  const [section] = row.sections;
  return (
    <>
      {row.help && <p className="text-sm text-slate-600">{row.help}</p>}
      {row.asked && (
        <p className="text-xs text-slate-600">
          Le DCE : « {shortTitle(row.asked.text, 140)} »
          <SourceLink source={row.asked.source} />
        </p>
      )}
      {(section || row.documents.length > 0) && (
        <p className="text-xs text-slate-600">
          {section && (
            <button
              type="button"
              className="text-sky-800 underline"
              onClick={() => onOpen("memoire", `chapter-${section.id}`)}
            >
              {chaptersLabel(row.sections.length)} du mémoire
            </button>
          )}
          {section && row.documents.length > 0 && " · "}
          {row.documents.length > 0 && documentsLabel(row.documents)}
        </p>
      )}
    </>
  );
}

function Value({ row }: { row: ToFillRow }) {
  return (
    <p
      className={`rounded-md px-3 py-2 text-sm break-words whitespace-pre-line ${TONE[row.state]}`}
    >
      {row.value}
    </p>
  );
}

function ChangeLink({ row }: { row: ToFillRow }) {
  if (!row.change) return null;
  const where = row.change.startsWith("/crm")
    ? "le CRM"
    : row.change.startsWith("/coffre")
      ? "le coffre-fort"
      : "le profil";
  return (
    <Link href={row.change} className={link}>
      Voir dans {where}
      <span className="sr-only"> : {row.label}</span>
    </Link>
  );
}

function AnswerForm({
  row,
  busy,
  editing,
  onSave,
  onCancel,
}: {
  row: ToFillRow;
  busy: boolean;
  editing: boolean;
  onSave: (answer: string) => void;
  onCancel: () => void;
}) {
  const [text, setText] = useState(editing ? (row.value ?? "") : "");
  const id = useId();
  const example = row.example
    ? `ex. ${row.example}`
    : answerExample(row.label).replace(/^Votre réponse.*/, "Votre réponse");
  const field = {
    id,
    value: text,
    maxLength: 2000,
    placeholder: example,
    autoFocus: editing,
    className: "w-full bg-white",
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setText(e.target.value),
  };
  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (text.trim()) onSave(text);
      }}
    >
      <label htmlFor={id} className="sr-only">
        {row.label}
      </label>
      <div className={editing ? "" : "rounded-md bg-amber-50 p-2"}>
        {/* what the memoir asks by itself is often a sentence */}
        {row.kind ? <Textarea rows={2} {...field} /> : <Input {...field} />}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" busy={busy} disabled={!text.trim()}>
          Enregistrer
        </Button>
        {editing && (
          <Button type="button" variant="ghost" onClick={onCancel}>
            Annuler
          </Button>
        )}
      </div>
    </form>
  );
}

/** « Garder pour les prochains dossiers ? », then for a person: do they agree to be named? */
function KeepQuestion({
  row,
  busy,
  focus,
  onKeep,
}: {
  row: ToFillRow;
  busy: boolean;
  focus: boolean;
  onKeep: (json: { keep: boolean; agreed?: boolean }) => void;
}) {
  const [naming, setNaming] = useState(false);
  return (
    <>
      <Value row={row} />
      {naming ? (
        <div className="space-y-2">
          <p className="text-sm font-semibold text-slate-900">
            Cette personne accepte d&apos;être nommée dans vos prochains
            mémoires ?
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              busy={busy}
              autoFocus
              onClick={() => onKeep({ keep: true, agreed: true })}
            >
              Oui, elle est d&apos;accord
            </Button>
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() => onKeep({ keep: true, agreed: false })}
            >
              Pas encore
            </Button>
          </div>
        </div>
      ) : (
        <div className="space-y-2">
          <p className="text-sm font-semibold text-slate-900">
            Garder pour les prochains dossiers ?
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              busy={busy}
              autoFocus={focus}
              onClick={() =>
                isPerson(row) ? setNaming(true) : onKeep({ keep: true })
              }
            >
              Oui
            </Button>
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() => onKeep({ keep: false })}
            >
              Non, ce dossier seulement
            </Button>
          </div>
        </div>
      )}
    </>
  );
}

/** « À confirmer »: accepted as it is, or changed first. */
function Proposal({
  row,
  busy,
  waits,
  onAccept,
  onAnswer,
}: {
  row: ToFillRow;
  busy: boolean;
  /** The memoir is being drafted: nothing is written in it meanwhile. */
  waits: boolean;
  onAccept: () => void;
  onAnswer: (answer: string) => void;
}) {
  const value = row.value ?? "";
  const [text, setText] = useState(value);
  const { question, action } = proposalText(row);
  const id = useId();
  const same = text.trim() === value.trim();
  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (same) onAccept();
        else if (text.trim()) onAnswer(text);
      }}
    >
      <label htmlFor={id} className="text-sm text-slate-700">
        {question}
      </label>
      {row.form === "words" ? (
        <div className="rounded-md bg-sky-50 p-2">
          <Textarea
            id={id}
            rows={value.length > 90 ? 3 : 2}
            maxLength={2000}
            value={text}
            onChange={(e) => setText(e.target.value)}
            className="w-full bg-white"
          />
        </div>
      ) : (
        <Value row={row} />
      )}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <Button
          type="submit"
          busy={busy}
          disabled={!text.trim() || (waits && same)}
        >
          {same ? action : "Enregistrer mon texte"}
        </Button>
        {same && row.form === "words" && (
          <span className="text-xs text-slate-600">
            ou changez le texte avant
          </span>
        )}
        {row.change && <ChangeLink row={row} />}
      </div>
    </form>
  );
}

/** Other ways out for a question of the memoir: the profile, or the sentence taken out. */
function SentenceLinks({
  row,
  busy,
  onAdd,
  onRemove,
}: {
  row: ToFillRow;
  busy: boolean;
  onAdd: (drawer: Drawer) => void;
  onRemove: () => void;
}) {
  const [removing, setRemoving] = useState(false);
  const drawer =
    row.kind && !answersHere(row.kind, row.label) ? KIND_META[row.kind] : null;
  if (row.sections.length === 0) return null;
  if (removing)
    return (
      <p className="flex flex-wrap items-center gap-3 text-sm">
        Retirer la phrase du mémoire ?
        <button
          type="button"
          autoFocus
          disabled={busy}
          className="font-semibold text-red-700 underline"
          onClick={onRemove}
        >
          Oui
        </button>
        <button
          type="button"
          className="underline"
          onClick={() => setRemoving(false)}
        >
          Non
        </button>
      </p>
    );
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1">
      {drawer?.button && row.kind && (
        <button
          type="button"
          className={link}
          disabled={busy}
          onClick={() => row.kind && onAdd(row.kind)}
        >
          {drawer.button}
        </button>
      )}
      <button
        type="button"
        className={link}
        disabled={busy}
        onClick={() => setRemoving(true)}
      >
        Nous ne l&apos;avons pas : retirer la phrase
      </button>
    </div>
  );
}
