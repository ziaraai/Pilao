"use client";

import { useState, type ReactNode } from "react";

import { Done } from "@/components/assistant/brief";
import { Icon } from "@/components/icon";
import { Loading } from "@/components/ui";
import { ApiError, apiDone, errorMessage } from "@/lib/api";
import {
  byDay,
  type AssistantNote,
  type PastTalk,
  type Reminder,
} from "@/lib/assistant";
import { useApi } from "@/lib/hooks";

/** What the assistant keeps for the person (ADR-087): their reminders, what they asked it to
 * remember, their earlier conversations. Read and removed by them alone. */
export function Kept({
  current,
  onTalk,
  onGone,
  onReminders,
}: {
  current: string | null; // the open conversation
  onTalk: (id: string) => void;
  onGone: (id: string) => void; // a conversation deleted
  onReminders: () => void;
}) {
  const reminders = useApi<Reminder[]>("/assistant/reminders");
  const notes = useApi<AssistantNote[]>("/assistant/notes");
  const talks = useApi<PastTalk[]>("/assistant/conversations");
  const [problem, setProblem] = useState<string | null>(null);

  async function remove(path: string, after: () => void) {
    setProblem(null);
    try {
      await apiDone(path, { method: "DELETE" });
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 404)) {
        setProblem(errorMessage(err));
        return;
      } // already gone
    }
    after();
  }

  return (
    <div className="space-y-7">
      {problem && (
        <p role="alert" className="text-sm text-red-700">
          {problem}
        </p>
      )}
      <Part
        title="Rappels"
        state={reminders}
        empty="Aucun. Dites par exemple : « Rappelle-moi lundi à 9 h d'appeler Dupont »."
      >
        {(all) =>
          all.map((r) => (
            <Line
              key={r.id}
              label={`Supprimer le rappel « ${r.text} »`}
              onRemove={() =>
                remove(`/assistant/reminders/${r.id}`, () => {
                  reminders.reload();
                  onReminders();
                })
              }
              action={
                r.due && (
                  <Done
                    id={r.id}
                    onDone={() => {
                      reminders.reload();
                      onReminders();
                    }}
                    onError={setProblem}
                  />
                )
              }
            >
              <span className="block text-[15px] text-slate-900 [overflow-wrap:anywhere]">
                {r.text}
              </span>
              <span className="block text-[13px] text-slate-600">{r.when}</span>
            </Line>
          ))
        }
      </Part>
      <Part
        title="Ce que je retiens"
        state={notes}
        empty="Rien. Dites par exemple : « Retiens que Dupont veut ses factures le 25 »."
      >
        {(all) =>
          all.map((n) => (
            <Line
              key={n.id}
              label={`Oublier « ${n.text} »`}
              onRemove={() => remove(`/assistant/notes/${n.id}`, notes.reload)}
            >
              <span className="block text-[15px] text-slate-900 [overflow-wrap:anywhere]">
                {n.text}
              </span>
            </Line>
          ))
        }
      </Part>
      <Part
        title="Conversations"
        state={talks}
        empty="Aucune. Elles restent ici 90 jours, pour vous seulement."
      >
        {(all) =>
          byDay(all).map(({ day, talks: ofDay }) => (
            <li key={day}>
              <p className="pt-2 text-[13px] text-slate-600">{day}</p>
              <ul>
                {ofDay.map((t) => (
                  <Line
                    key={t.id}
                    label={`Supprimer la conversation « ${t.title} »`}
                    onRemove={() =>
                      remove(`/assistant/conversations/${t.id}`, () => {
                        talks.reload();
                        onGone(t.id);
                      })
                    }
                  >
                    <button
                      type="button"
                      onClick={() => onTalk(t.id)}
                      aria-current={t.id === current || undefined}
                      className="block min-h-10 w-full truncate rounded-lg text-left text-[15px] text-slate-900 hover:underline focus-visible:outline-2 focus-visible:outline-brand-navy aria-[current]:font-semibold"
                    >
                      {t.title}
                    </button>
                  </Line>
                ))}
              </ul>
            </li>
          ))
        }
      </Part>
    </div>
  );
}

function Part<T>({
  title,
  state,
  empty,
  children,
}: {
  title: string;
  state: { data?: T[]; error: string | null };
  empty: string;
  children: (all: T[]) => ReactNode;
}) {
  return (
    <section aria-label={title} className="space-y-1">
      <h3 className="text-base font-semibold text-slate-900">{title}</h3>
      {state.error && !state.data ? (
        <p role="alert" className="text-sm text-red-700">
          {state.error}
        </p>
      ) : !state.data ? (
        <Loading />
      ) : state.data.length === 0 ? (
        <p className="text-sm text-slate-600">{empty}</p>
      ) : (
        <ul>{children(state.data)}</ul>
      )}
    </section>
  );
}

function Line({
  label,
  onRemove,
  action,
  children,
}: {
  label: string;
  onRemove: () => Promise<void>;
  action?: ReactNode;
  children: ReactNode;
}) {
  const [busy, setBusy] = useState(false);
  const [sure, setSure] = useState(false); // gone for good: asked once more, on the same button
  return (
    <li className="flex items-center gap-2 py-1">
      <div className="min-w-0 flex-1">{children}</div>
      {action}
      <button
        type="button"
        aria-label={sure ? `${label} : confirmer` : label}
        title="Supprimer"
        disabled={busy}
        onBlur={() => setSure(false)}
        onClick={async () => {
          if (!sure) {
            setSure(true);
            return;
          }
          setBusy(true);
          await onRemove();
          setBusy(false);
          setSure(false);
        }}
        className={`grid h-10 min-w-10 shrink-0 place-items-center rounded-full focus-visible:outline-2 focus-visible:outline-brand-navy disabled:opacity-40 ${sure ? "border border-red-300 px-3.5 text-sm font-semibold text-red-700 hover:bg-red-50" : "text-slate-500 hover:bg-slate-100 hover:text-slate-900"}`}
      >
        {sure ? (
          "Supprimer"
        ) : (
          <Icon name="trash" className="h-[18px] w-[18px]" />
        )}
      </button>
    </li>
  );
}
