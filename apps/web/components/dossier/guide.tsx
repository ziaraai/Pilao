"use client";

import { useRouter } from "next/navigation";
import { type KeyboardEvent, type ReactNode, useEffect, useRef } from "react";

import { LevelBadge, StatTile } from "@/components/blocks";
import { Icon } from "@/components/icon";
import { Alert, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { useMe } from "@/lib/auth";
import type { TabId, Tile, TodoItem } from "@/lib/dossier";
import type { GuideStep, NextStep } from "@/lib/guide";
import { useAction } from "@/lib/hooks";
import { hasModule } from "@/lib/modules";

/**
 * The guided dossier (ADR-053): the key facts, the steps with where the answer stands, and the
 * one thing to do next. The detail of a step opens only when the user clicks it.
 */

export function KeyFacts({ tiles }: { tiles: Tile[] }) {
  return (
    <section
      aria-label="Chiffres clés"
      className="grid grid-cols-2 gap-3 @2xl/page:grid-cols-4"
    >
      {tiles.map((t) => (
        <StatTile key={t.label} {...t} />
      ))}
    </section>
  );
}

function Check({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth="3"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M5 12l5 5L20 7" />
    </svg>
  );
}

const STATE_TEXT: Record<GuideStep["state"], string> = {
  done: "fait",
  current: "étape en cours",
  todo: "à venir",
};

/** One step takes the keyboard focus (the open one, else the current one, else the first); the
 * arrows go from one to the next. */
function useStepKeys(steps: GuideStep[], open: TabId | null) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const focusable =
    open ?? steps.find((s) => s.state === "current")?.id ?? steps[0]?.id;

  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    const keys = ["ArrowRight", "ArrowLeft", "Home", "End"];
    if (!keys.includes(e.key)) return;
    e.preventDefault();
    const i = steps.findIndex(
      (s) =>
        s.id === (document.activeElement as HTMLElement | null)?.dataset.step,
    );
    const n = steps.length;
    const next =
      e.key === "Home"
        ? 0
        : e.key === "End"
          ? n - 1
          : (Math.max(i, 0) + (e.key === "ArrowRight" ? 1 : -1) + n) % n;
    refs.current[steps[next].id]?.focus();
  }
  return { refs, focusable, onKey };
}

const stepName = (s: GuideStep, i: number) =>
  `${i + 1}. ${s.label} — ${s.note} (${STATE_TEXT[s.state]})`;

/** The steps, as tabs: none is open until the user clicks one. */
export function StepBar({
  steps,
  open,
  onSelect,
}: {
  steps: GuideStep[];
  open: TabId | null;
  onSelect: (id: TabId) => void;
}) {
  const { refs, focusable, onKey } = useStepKeys(steps, open);
  const done = steps.filter((s) => s.state === "done").length;
  const total = steps.length;

  return (
    <section
      aria-label="Avancement du dossier"
      className="rounded-lg border border-slate-300 bg-white p-4 shadow-sm"
    >
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-sm text-slate-600">
        <p>
          <b className="text-slate-900">
            {done} étape{done > 1 ? "s" : ""} sur {total}
          </b>{" "}
          terminée{done > 1 ? "s" : ""}
        </p>
        <p className="text-xs">Cliquez sur une étape pour ouvrir son détail.</p>
      </div>
      <div
        className="mb-3 h-1.5 overflow-hidden rounded-full bg-slate-200"
        aria-hidden="true"
      >
        <span
          className="block h-full rounded-full bg-brand-green transition-[width] duration-500"
          style={{
            width: `${Math.max(4, (done / Math.max(total, 1)) * 100)}%`,
          }}
        />
      </div>
      <div
        role="tablist"
        aria-label="Étapes du dossier"
        onKeyDown={onKey}
        className="grid grid-cols-3 gap-1.5 @2xl/page:auto-cols-fr @2xl/page:grid-flow-col @2xl/page:grid-cols-none"
      >
        {steps.map((s, i) => {
          const selected = s.id === open;
          return (
            <button
              key={s.id}
              ref={(el) => {
                refs.current[s.id] = el;
              }}
              type="button"
              role="tab"
              id={`tab-${s.id}`}
              data-step={s.id}
              aria-selected={selected}
              aria-controls={`panel-${s.id}`}
              aria-current={s.state === "current" ? "step" : undefined}
              aria-label={stepName(s, i)}
              tabIndex={s.id === focusable ? 0 : -1}
              onClick={() => onSelect(s.id)}
              className={`flex min-h-14 min-w-0 flex-col items-center gap-1 rounded-md border px-1.5 py-2 text-center focus-visible:outline-2 focus-visible:outline-brand-navy @5xl/page:flex-row @5xl/page:gap-2.5 @5xl/page:px-2.5 @5xl/page:text-left ${
                selected
                  ? "border-brand-navy bg-slate-50 ring-1 ring-brand-navy"
                  : "border-transparent hover:border-slate-300 hover:bg-slate-50"
              }`}
            >
              <span
                className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                  s.state === "done"
                    ? "bg-emerald-600 text-white"
                    : s.state === "current"
                      ? "bg-brand-navy text-white"
                      : "border-2 border-slate-300 text-slate-500"
                }`}
                aria-hidden="true"
              >
                {s.state === "done" ? <Check /> : i + 1}
              </span>
              <span className="flex min-w-0 flex-col break-words">
                <span
                  className={`text-sm leading-tight font-semibold ${s.state === "todo" ? "text-slate-600" : "text-slate-900"}`}
                >
                  {s.label}
                </span>
                <span
                  className={`text-xs leading-tight ${s.alert ? "font-semibold text-red-700" : "text-slate-500"}`}
                >
                  {s.note}
                </span>
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}

/** A step open (ADR-106): the dossier in one line, which leads back to its overview. */
export function TopLine({
  title,
  detail,
  onBack,
  menu,
}: {
  title: string;
  /** The buyer, the days left. */
  detail: string;
  onBack: () => void;
  menu: ReactNode;
}) {
  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        onClick={onBack}
        aria-label="Revenir à la vue d'ensemble du dossier"
        title="Vue d'ensemble"
        className="-ml-2 grid h-11 w-11 shrink-0 place-items-center rounded-full text-brand-navy hover:bg-sidebar focus-visible:outline-2 focus-visible:outline-brand-navy"
      >
        <Icon name="back" className="h-5 w-5" />
      </button>
      <div className="min-w-0 flex-1 leading-tight">
        <h1 className="truncate text-base font-semibold text-brand-navy">
          {title}
        </h1>
        <p className="truncate text-sm text-slate-600">{detail}</p>
      </div>
      {menu}
    </div>
  );
}

/** The same steps, small: they stay in reach and leave the page to the open one. */
export function StepPills({
  steps,
  open,
  onSelect,
}: {
  steps: GuideStep[];
  open: TabId | null;
  onSelect: (id: TabId) => void;
}) {
  const { refs, focusable, onKey } = useStepKeys(steps, open);
  const bar = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // on a phone the bar is longer than the screen: the open step is in sight
    const pill = open && refs.current[open];
    if (pill && bar.current)
      bar.current.scrollLeft =
        pill.offsetLeft - (bar.current.clientWidth - pill.offsetWidth) / 2;
  }, [open, refs]);
  return (
    <div
      ref={bar}
      role="tablist"
      aria-label="Étapes du dossier"
      onKeyDown={onKey}
      className="relative -mx-4 flex gap-1 overflow-x-auto px-4 [contain:inline-size] [scrollbar-width:none] lg:mx-0 lg:px-0"
    >
      {steps.map((s, i) => {
        const selected = s.id === open;
        return (
          <button
            key={s.id}
            ref={(el) => {
              refs.current[s.id] = el;
            }}
            type="button"
            role="tab"
            id={`tab-${s.id}`}
            data-step={s.id}
            aria-selected={selected}
            aria-controls={`panel-${s.id}`}
            aria-current={s.state === "current" ? "step" : undefined}
            aria-label={stepName(s, i)}
            title={s.note}
            tabIndex={s.id === focusable ? 0 : -1}
            onClick={() => onSelect(s.id)}
            className={`flex min-h-11 shrink-0 items-center gap-1.5 rounded-full px-3.5 text-sm font-medium focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-navy ${
              selected
                ? "bg-brand-navy text-white focus-visible:outline-white"
                : "text-slate-600 hover:bg-sidebar hover:text-brand-navy"
            }`}
          >
            {s.state === "done" && (
              <Check
                className={`h-4 w-4 ${selected ? "text-brand-green" : "text-emerald-700"}`}
              />
            )}
            {s.label}
            {s.alert && (
              <span aria-hidden className="h-2 w-2 rounded-full bg-red-600" />
            )}
          </button>
        );
      })}
    </div>
  );
}

/** At the foot of an open step: what comes next, in one line. */
export function NextStepLine({
  next,
  openStep,
  onOpen,
}: {
  next: NextStep;
  openStep: TabId;
  onOpen: (id: TabId, anchor?: string) => void;
}) {
  const { id, other } = next;
  if (!id || !next.action || next.result) return null;
  // what is to do is on the screen: only the way to go on without waiting, when there is one
  if (id === openStep)
    return other ? (
      <div className="border-t border-slate-300 pt-5">
        <Button variant="secondary" onClick={() => onOpen(other.id)}>
          {other.label}
        </Button>
      </div>
    ) : null;
  return (
    <section
      aria-label="Prochaine étape"
      className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-t border-slate-300 pt-5"
    >
      <p className="text-sm text-slate-600">
        Prochaine étape
        <span className="block text-base font-semibold text-brand-navy">
          {next.title}
        </span>
      </p>
      <Button
        variant="secondary"
        onClick={() => onOpen(id, next.deposit ? undefined : next.anchor)}
      >
        {next.deposit ? "Voir le dossier final" : next.action}
      </Button>
    </section>
  );
}

/** A won dossier, for a company with the CRM: its maintenance contract, made once (the same
 * contract when it is already there), then opened. */
function CrmContractButton({ bidId }: { bidId: string }) {
  const router = useRouter();
  const make = useAction();
  return (
    <>
      <Button
        busy={make.busy}
        onClick={async () => {
          const contract = await make.run(() =>
            api<{ id: string }>(`/crm/bids/${bidId}/contract`, {
              method: "POST",
            }),
          );
          if (contract) router.push(`/crm/contrats/${contract.id}`);
        }}
      >
        Créer le contrat dans le CRM
      </Button>
      {make.error && <Alert tone="danger">{make.error}</Alert>}
    </>
  );
}

/** The one thing to do next, its button, and up to three reminders from the analysis. */
export function NextStepCard({
  bidId,
  next,
  openStep,
  consultation,
  reminders,
  more,
  lastStep,
  status,
  busy,
  error,
  onOpen,
  onStatus,
}: {
  /** The dossier: a won one gets « Créer le contrat dans le CRM » with the CRM module. */
  bidId?: string;
  next: NextStep;
  /** The step whose detail is open below: its button would only repeat it. */
  openStep: TabId | null;
  consultation: boolean;
  reminders: TodoItem[];
  more: number;
  lastStep: TabId;
  status: string;
  busy: boolean;
  error: string | null;
  onOpen: (id: TabId, anchor?: string) => void;
  onStatus: (status: "submitted" | "won" | "lost") => void;
}) {
  const { me } = useMe();
  const crm =
    status === "won" &&
    !!bidId &&
    me.sees_prices &&
    hasModule(me.modules, "crm");
  const over = next.id === null;
  let buttons: React.ReactNode = null;
  if (next.result)
    buttons = (
      <>
        <Button busy={busy} onClick={() => onStatus("won")}>
          Marché gagné
        </Button>
        <Button
          variant="secondary"
          disabled={busy}
          onClick={() => onStatus("lost")}
        >
          Marché perdu
        </Button>
      </>
    );
  else if (next.deposit && consultation)
    buttons = (
      <>
        <Button onClick={() => onOpen("devis")}>{next.action}</Button>
        <Button
          variant="secondary"
          busy={busy}
          onClick={() => onStatus("submitted")}
        >
          J&apos;ai envoyé le devis
        </Button>
      </>
    );
  else if (next.deposit)
    buttons = (
      <>
        <Button busy={busy} onClick={() => onStatus("submitted")}>
          {next.action}
        </Button>
        <Button variant="secondary" onClick={() => onOpen("export")}>
          Revoir le dossier final
        </Button>
      </>
    );
  else if (next.action && next.id && (next.id !== openStep || next.anchor)) {
    const id = next.id;
    const other = next.other;
    buttons = (
      <>
        <Button onClick={() => onOpen(id, next.anchor)}>{next.action}</Button>
        {other && other.id !== openStep && (
          <Button variant="secondary" onClick={() => onOpen(other.id)}>
            {other.label}
          </Button>
        )}
      </>
    );
  }
  const shown = reminders.filter((r) => r.anchor !== next.anchor);

  return (
    <section
      aria-labelledby="prochaine-etape"
      className="space-y-3 rounded-xl border-2 border-brand-navy bg-white p-5 shadow-sm"
    >
      <p className="text-xs font-bold tracking-wide text-slate-600 uppercase">
        {next.elsewhere
          ? "À faire par un autre compte"
          : over
            ? "Dossier terminé"
            : next.result
              ? "Offre déposée"
              : `Prochaine étape · ${next.index} sur ${next.total}`}
      </p>
      <h2 id="prochaine-etape" className="text-xl font-bold text-brand-navy">
        {next.title}
      </h2>
      <p className="max-w-prose text-sm text-slate-700">{next.text}</p>
      {next.id && next.id === openStep && !buttons && (
        <p className="text-sm font-semibold text-brand-navy">
          Le détail de cette étape est ouvert ci-dessous.
        </p>
      )}
      {(buttons || ["won", "lost"].includes(status)) && (
        <div className="flex flex-wrap items-center gap-2">
          {buttons}
          {crm && bidId && <CrmContractButton bidId={bidId} />}
          {["won", "lost"].includes(status) &&
            (me.sees_prices || !consultation) && (
              <Button
                variant="ghost"
                onClick={() => onOpen(lastStep, "resultat")}
              >
                {me.sees_prices
                  ? "Ajouter le montant et le rang"
                  : "Ajouter le rang"}
              </Button>
            )}
        </div>
      )}
      {error && <Alert tone="danger">{error}</Alert>}
      {!over && !next.result && shown.length > 0 && (
        <div className="border-t border-slate-200 pt-3">
          <p className="mb-1 text-sm font-semibold text-slate-800">
            À ne pas oublier
          </p>
          <ul className="divide-y divide-slate-100">
            {shown.map((item) => (
              <li key={`${item.level}-${item.title}`}>
                <button
                  type="button"
                  onClick={() => onOpen(item.tab, item.anchor)}
                  className="flex min-h-11 w-full items-start gap-3 py-2 text-left hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-brand-navy"
                >
                  <span className="shrink-0 pt-0.5">
                    <LevelBadge level={item.level} />
                  </span>
                  <span className="text-sm font-medium text-brand-navy">
                    {item.title}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {more > 0 && (
            <button
              type="button"
              onClick={() => onOpen("analyse")}
              className="mt-1 text-sm font-semibold text-sky-800 underline"
            >
              + {more} autre{more > 1 ? "s" : ""} point{more > 1 ? "s" : ""}{" "}
              dans l&apos;analyse
            </button>
          )}
        </div>
      )}
    </section>
  );
}
