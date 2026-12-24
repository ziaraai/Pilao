"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Icon } from "@/components/icon";
import { apiDone, errorMessage } from "@/lib/api";
import {
  briefIcon,
  inApp,
  ringing,
  type Brief,
  type BriefLine,
  type Reminder,
} from "@/lib/assistant";
import { useApi } from "@/lib/hooks";

const EVERY = 60_000; // ms: a reminder is said within the minute
const DONE =
  "min-h-10 shrink-0 rounded-full border border-slate-200 bg-white px-3.5 text-sm font-semibold text-slate-900 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-brand-navy disabled:opacity-50";

/** The person's reminders, read again every minute while the page is looked at. */
export function useReminders() {
  const { data, reload } = useApi<Reminder[]>("/assistant/reminders");
  const [closed, setClosed] = useState<string[]>([]);
  useEffect(() => {
    const look = () => {
      if (document.visibilityState === "visible") reload();
    };
    const timer = setInterval(look, EVERY);
    document.addEventListener("visibilitychange", look);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, [reload]);
  const all = data ?? [];
  return {
    due: all.filter((r) => r.due),
    toShow: ringing(all, closed),
    close: (id: string) => setClosed((ids) => [...ids, id]),
    reload,
  };
}

/** « C'est fait », wherever a reminder shows. */
export function Done({
  id,
  onDone,
  onError,
}: {
  id: string;
  onDone: () => void;
  onError: (message: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  return (
    <button
      type="button"
      disabled={busy}
      className={DONE}
      onClick={async () => {
        setBusy(true);
        try {
          await apiDone(`/assistant/reminders/${id}/done`, { method: "POST" });
          onDone();
        } catch (err) {
          onError(errorMessage(err));
          setBusy(false);
        }
      }}
    >
      C&apos;est fait
    </button>
  );
}

/** A reminder whose time has come, above the bubble. */
export function Ringing({
  reminders,
  onDone,
  onClose,
}: {
  reminders: Reminder[];
  onDone: () => void;
  onClose: (id: string) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const first = reminders[0];
  const href = inApp(first.href);
  return (
    <div
      role="status"
      className="w-[min(22rem,calc(100vw-2rem))] space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-lg"
    >
      <div className="flex items-start gap-3">
        <Icon name="bell" className="mt-0.5 h-5 w-5 text-brand-navy" />
        <div className="min-w-0 flex-1">
          <p className="text-[15px] font-semibold text-slate-900 [overflow-wrap:anywhere]">
            {first.text}
          </p>
          <p className="text-sm text-slate-600">
            Rappel. {first.when}
            {reminders.length > 1 &&
              `, et ${reminders.length - 1} autre${reminders.length > 2 ? "s" : ""}`}
          </p>
        </div>
      </div>
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Done key={first.id} id={first.id} onDone={onDone} onError={setError} />
        {href && (
          <Link
            href={href}
            onClick={() => onClose(first.id)}
            className={`${DONE} inline-flex items-center`}
          >
            Ouvrir la fiche
          </Link>
        )}
        <button
          type="button"
          onClick={() => onClose(first.id)}
          className="min-h-10 rounded-full px-3 text-sm font-semibold text-slate-600 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-brand-navy"
        >
          Plus tard
        </button>
      </div>
    </div>
  );
}

function Row({ line }: { line: BriefLine }) {
  return (
    <>
      <Icon name={briefIcon(line.kind)} className="h-5 w-5 text-slate-500" />
      <span className="min-w-0 flex-1">
        <span className="line-clamp-2 text-sm font-semibold text-slate-900 [overflow-wrap:anywhere]">
          {line.title}
        </span>
        {line.detail && (
          <span className="line-clamp-2 text-[13px] text-slate-600">
            {line.detail}
          </span>
        )}
      </span>
    </>
  );
}

const ROW = "flex min-w-0 flex-1 items-center gap-3 px-3.5 py-2.5";

/** « Le point du jour »: what the window opens on, before anything is asked. */
export function DayBrief({
  onOpen,
  onDone,
}: {
  onOpen: () => void;
  onDone: () => void;
}) {
  const { data, error, reload } = useApi<Brief>("/assistant/brief");
  const [problem, setProblem] = useState<string | null>(null);
  if (!data)
    return error ? null : (
      <div
        role="status"
        aria-label="Lecture du point du jour"
        className="h-40 animate-pulse rounded-2xl bg-slate-50 motion-reduce:animate-none"
      />
    );
  const more = inApp(data.more_href);
  return (
    <section aria-label="Le point du jour" className="space-y-2">
      <h3 className="text-sm text-slate-600 first-letter:uppercase">
        {data.day}
      </h3>
      {data.lines.length === 0 ? (
        <p className="text-[15px] text-slate-900">
          Rien d&apos;urgent aujourd&apos;hui.
        </p>
      ) : (
        <ul className="overflow-hidden rounded-2xl border border-slate-200">
          {data.lines.map((line) => {
            const href = inApp(line.href);
            return (
              <li
                key={`${line.kind}-${line.id ?? line.href}-${line.title}`}
                className="flex items-center border-b border-slate-200 last:border-b-0"
              >
                {href ? (
                  <Link
                    href={href}
                    onClick={onOpen}
                    className={`${ROW} hover:bg-slate-50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-navy`}
                  >
                    <Row line={line} />
                    {!line.id && (
                      <Icon name="chevron" className="h-4 w-4 text-slate-400" />
                    )}
                  </Link>
                ) : (
                  <div className={ROW}>
                    <Row line={line} />
                  </div>
                )}
                {line.id && (
                  <span className="pr-3">
                    <Done
                      id={line.id}
                      onDone={() => {
                        reload();
                        onDone();
                      }}
                      onError={setProblem}
                    />
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {problem && (
        <p role="alert" className="text-sm text-red-700">
          {problem}
        </p>
      )}
      {data.more > 0 && more && (
        <Link
          href={more}
          onClick={onOpen}
          className="inline-block py-1 text-sm font-semibold text-brand-navy underline"
        >
          {data.more === 1
            ? "Encore une chose à voir"
            : `Encore ${data.more} choses à voir`}
        </Link>
      )}
    </section>
  );
}
