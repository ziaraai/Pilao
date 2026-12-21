"use client";

import { useParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";

import { AgentPicks } from "@/components/crm/agent-picks";
import { AgentVisitCard } from "@/components/crm/agent-visit";
import { Alert, Loading } from "@/components/ui";
import { agentApi } from "@/lib/agent-api";
import { ApiError, errorMessage } from "@/lib/api";
import {
  type PendingPress,
  agentDayTitle,
  dropSent,
  parisToday,
  pendingFor,
  queuePress,
  readQueue,
} from "@/lib/crm-execution";
import type { AgentPage, AgentVisit } from "@/lib/types";

const RETRY_MS = 30_000;

function storageKey(token: string): string {
  return `pilao_agent_${token}`;
}

function loadQueue(token: string): PendingPress[] {
  try {
    return readQueue(window.localStorage.getItem(storageKey(token)));
  } catch {
    return [];
  }
}

function saveQueue(token: string, queue: PendingPress[]): void {
  try {
    if (queue.length)
      window.localStorage.setItem(storageKey(token), JSON.stringify(queue));
    else window.localStorage.removeItem(storageKey(token));
  } catch {
    // no storage (private window): the press then waits only while the page stays open
  }
}

const isOffline = (err: unknown) => err instanceof ApiError && err.status === 0;

/** The agent's page (ADR-059): no account, no password, the link is the key. Today and the
 * next six days, « J'arrive » / « Je pars » kept on the phone when the network is lost. */
export default function AgentPageScreen() {
  return (
    <Suspense>
      <AgentScreen />
    </Suspense>
  );
}

function AgentScreen() {
  const { token } = useParams<{ token: string }>();
  const [page, setPage] = useState<AgentPage | null>(null);
  const [closed, setClosed] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [queue, setQueue] = useState<PendingPress[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const flushing = useRef(false);

  const load = useCallback(async () => {
    try {
      setPage(await agentApi<AgentPage>(token, ""));
      setOffline(false);
      setLoadError(null);
    } catch (err) {
      if (err instanceof ApiError && err.code === "link_closed")
        setClosed(err.message);
      else if (isOffline(err)) setOffline(true);
      else setLoadError(errorMessage(err));
    }
  }, [token]);

  const keep = useCallback(
    (next: PendingPress[]) => {
      setQueue(next);
      saveQueue(token, next);
    },
    [token],
  );

  const replace = (visit: AgentVisit) =>
    setPage(
      (p) =>
        p && {
          ...p,
          days: p.days.map((d) => ({
            ...d,
            visits: d.visits.map((v) => (v.id === visit.id ? visit : v)),
          })),
        },
    );

  /** Sends what waits, in order; stops at the first press the network still refuses. */
  const flush = useCallback(async () => {
    if (flushing.current) return;
    flushing.current = true;
    let waiting = loadQueue(token);
    let sent = false;
    try {
      for (const press of [...waiting]) {
        try {
          await agentApi(token, `/visits/${press.visitId}/${press.kind}`, {
            json: { at: press.at },
          });
          sent = true;
        } catch (err) {
          if (isOffline(err)) break;
          setErrors((e) => ({ ...e, [press.visitId]: errorMessage(err) }));
        }
        waiting = dropSent(waiting, press);
        keep(waiting);
      }
    } finally {
      flushing.current = false;
    }
    if (sent) await load();
  }, [token, keep, load]);

  useEffect(() => {
    // The page loads once its address is known; what waited on the phone goes first.
    setQueue(loadQueue(token));
    void flush().then(load);
  }, [token, flush, load]);

  useEffect(() => {
    if (queue.length === 0) return;
    const retry = () => void flush();
    window.addEventListener("online", retry);
    const timer = setInterval(retry, RETRY_MS);
    return () => {
      window.removeEventListener("online", retry);
      clearInterval(timer);
    };
  }, [queue.length, flush]);

  async function press(visit: AgentVisit, kind: "arrive" | "leave") {
    const at = new Date().toISOString();
    setErrors((e) => {
      const rest = { ...e };
      delete rest[visit.id];
      return rest;
    });
    // An arrival still waiting goes first, so the departure waits behind it.
    if (kind === "leave" && pendingFor(queue, visit.id).arrive) {
      keep(queuePress(queue, { visitId: visit.id, kind, at }));
      void flush();
      return;
    }
    setBusy(visit.id);
    try {
      replace(
        await agentApi<AgentVisit>(token, `/visits/${visit.id}/${kind}`, {
          json: { at },
        }),
      );
    } catch (err) {
      if (isOffline(err)) {
        keep(queuePress(queue, { visitId: visit.id, kind, at }));
        setOffline(true);
      } else setErrors((e) => ({ ...e, [visit.id]: errorMessage(err) }));
    } finally {
      setBusy(null);
    }
  }

  if (closed)
    return (
      <div className="pt-10">
        <Alert tone="warning">{closed}</Alert>
      </div>
    );
  if (!page)
    return loadError || offline ? (
      <div className="pt-10">
        <Alert tone="danger">
          {loadError ??
            "Pas de réseau pour le moment. La page s'affichera dès le retour du réseau."}
        </Alert>
      </div>
    ) : (
      <Loading />
    );

  const today = parisToday();
  const firstName = page.agent_name.split(" ")[0] || page.agent_name;
  const days = page.days.filter((d) => d.visits.length > 0);

  return (
    <div className="space-y-5">
      <header className="space-y-1">
        <h1 className="text-2xl font-bold text-brand-navy">
          Bonjour {firstName}
        </h1>
        <p className="text-sm text-slate-700">
          Vos passages d&apos;aujourd&apos;hui et des 6 prochains jours.
        </p>
      </header>
      {offline && (
        <Alert tone="warning">
          Pas de réseau : vos appuis sont gardés sur le téléphone et seront
          envoyés dès le retour du réseau.
        </Alert>
      )}
      {loadError && <Alert tone="danger">{loadError}</Alert>}
      {page.picks && page.picks.length > 0 && (
        <AgentPicks
          token={token}
          days={page.picks}
          onChange={(picks) => setPage((p) => p && { ...p, picks })}
        />
      )}
      {days.length === 0 ? (
        <p className="rounded-xl bg-white p-4 text-slate-700 shadow-sm ring-1 ring-slate-200">
          Aucun passage prévu cette semaine.
        </p>
      ) : (
        days.map((d) => (
          <section key={d.day} className="space-y-3">
            <h2 className="text-base font-bold text-slate-900">
              {agentDayTitle(d.day, today)}
            </h2>
            {d.visits.map((v) => (
              <AgentVisitCard
                key={v.id}
                token={token}
                visit={v}
                pending={pendingFor(queue, v.id)}
                products={page.products}
                error={errors[v.id] ?? null}
                busy={busy === v.id}
                onPress={(kind) => void press(v, kind)}
                onChanged={replace}
                onReported={() => void load()}
              />
            ))}
          </section>
        ))
      )}
    </div>
  );
}
