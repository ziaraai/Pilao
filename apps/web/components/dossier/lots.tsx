"use client";

import { useState } from "react";

import { Icon } from "@/components/icon";
import { PaidButton } from "@/components/paid-button";
import { Alert, Badge, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { euros } from "@/lib/dossier";
import { useAction } from "@/lib/hooks";
import { firstLots, keptAs, yourLots } from "@/lib/lots";
import type { Bid, LotChoice, MarketLots } from "@/lib/types";

/** Which lots the company answers (ADR-107): asked in the place of the opinion while it is not
 * known, then a line one can change. Choosing is free; reading the DCE again is a second click. */
export function Lots({
  bidId,
  lots,
  busy,
  onChosen,
  onRun,
}: {
  bidId: string;
  lots: MarketLots;
  /** The DCE is being read again. */
  busy: boolean;
  onChosen: () => void;
  onRun: () => Promise<unknown>;
}) {
  const [changing, setChanging] = useState(false);
  const own = yourLots(lots);
  if (lots.asked || changing || !own)
    return (
      <LotList
        bidId={bidId}
        choices={lots.choices}
        onChosen={() => {
          setChanging(false);
          onChosen();
        }}
        onCancel={lots.asked ? undefined : () => setChanging(false)}
      />
    );
  return (
    <div className="space-y-3 rounded-2xl bg-white px-5 py-3.5 ring-1 ring-slate-200 ring-inset">
      <div className="flex items-center gap-3">
        <p className="min-w-0 flex-1 text-[15px]">
          <span className="block text-sm font-semibold text-slate-600">
            {own.title}
          </span>
          <span className="font-semibold text-brand-navy">{own.text}</span>
        </p>
        <Button variant="ghost" onClick={() => setChanging(true)}>
          Changer
        </Button>
      </div>
      {lots.read_again && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-slate-200 pt-3">
          <p className="min-w-0 flex-1 basis-60 text-sm text-slate-700">
            Le DCE a été lu avant ce choix : des points peuvent parler
            d&apos;autres lots.
          </p>
          <PaidButton
            action="dce_analysis"
            label={
              own.title === "Votre lot"
                ? "Relire le DCE pour ce lot"
                : "Relire le DCE pour ces lots"
            }
            variant="secondary"
            busy={busy}
            onClick={onRun}
          />
        </div>
      )}
    </div>
  );
}

function LotList({
  bidId,
  choices,
  onChosen,
  onCancel,
}: {
  bidId: string;
  choices: LotChoice[];
  onChosen: () => void;
  onCancel?: () => void;
}) {
  const [all, setAll] = useState(false);
  // null: one lot, a click is enough; else the lots ticked
  const [ticked, setTicked] = useState<string[] | null>(null);
  const save = useAction();
  const shown = all ? choices : firstLots(choices);
  const choose = async (labels: string[]) => {
    const kept = await save.run(() =>
      api<Bid>(`/bids/${bidId}`, {
        method: "PATCH",
        json: { lot_label: keptAs(labels, choices) },
      }),
    );
    if (kept) onChosen();
  };
  return (
    <div className="space-y-3">
      <ul
        className="space-y-2"
        aria-label={ticked ? "Vos lots" : "Le lot auquel vous répondez"}
      >
        {shown.map((lot) => {
          const on = ticked?.includes(lot.label) ?? lot.chosen;
          return (
            <li key={lot.label}>
              <button
                type="button"
                role={ticked ? "checkbox" : undefined}
                aria-checked={ticked ? on : undefined}
                disabled={save.busy}
                onClick={() =>
                  ticked
                    ? setTicked(
                        on
                          ? ticked.filter((l) => l !== lot.label)
                          : [...ticked, lot.label],
                      )
                    : choose([lot.label])
                }
                className={`flex min-h-12 w-full items-center gap-3 rounded-xl px-4 py-2.5 text-left text-[15px] ring-inset hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-navy disabled:opacity-60 ${on ? "bg-sky-50 ring-2 ring-sky-600" : "bg-white ring-1 ring-slate-300"}`}
              >
                {ticked && (
                  <span
                    aria-hidden
                    className={`flex h-5 w-5 shrink-0 items-center justify-center rounded ${on ? "bg-brand-navy text-white" : "ring-1 ring-slate-400 ring-inset"}`}
                  >
                    {on && <Icon name="check" className="h-3.5 w-3.5" />}
                  </span>
                )}
                <span className="min-w-0 flex-1 font-semibold text-brand-navy">
                  {lot.label}
                  {lot.amount_eur_ht != null && (
                    <span className="block text-sm font-normal text-slate-600">
                      {euros(lot.amount_eur_ht)}
                    </span>
                  )}
                </span>
                {lot.fits && <Badge tone="ok">Votre métier</Badge>}
              </button>
            </li>
          );
        })}
      </ul>
      {ticked && (
        <Button
          busy={save.busy}
          disabled={!ticked.length}
          onClick={() => choose(ticked)}
        >
          {ticked.length > 1
            ? `Répondre à ces ${ticked.length} lots`
            : "Répondre à ce lot"}
        </Button>
      )}
      <div className="-ml-2 flex flex-wrap items-center gap-x-1 gap-y-1">
        {shown.length < choices.length && (
          <Button variant="ghost" onClick={() => setAll(true)}>
            Voir les {choices.length} lots
          </Button>
        )}
        <Button
          variant="ghost"
          disabled={save.busy}
          onClick={() => setTicked(ticked ? null : [])}
        >
          {ticked ? "Un seul lot" : "Plusieurs lots"}
        </Button>
        {!ticked && (
          <Button
            variant="ghost"
            disabled={save.busy}
            onClick={() => choose(choices.map((c) => c.label))}
          >
            Tous les lots
          </Button>
        )}
        {onCancel && (
          <Button variant="ghost" onClick={onCancel}>
            Annuler
          </Button>
        )}
      </div>
      {save.error && <Alert tone="danger">{save.error}</Alert>}
    </div>
  );
}
