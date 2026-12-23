"use client";

import { SourceLink } from "@/components/dossier/source";
import { Alert, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { type DeadlineTake, deadlineTexts } from "@/lib/deadline";
import { useAction } from "@/lib/hooks";
import type { Bid } from "@/lib/types";

/** The date of the dossier moved, or the DCE gives another one (ADR-075). */
export function DeadlineNoteCard({
  bid,
  onSaved,
}: {
  bid: Bid;
  onSaved: (bid: Bid) => void;
}) {
  const action = useAction();
  const said = deadlineTexts(bid);
  if (!said) return null;

  async function take(which: DeadlineTake) {
    const updated = await action.run(() =>
      api<Bid>(`/bids/${bid.id}/deadline`, {
        method: "POST",
        json: { take: which },
      }),
    );
    if (updated) onSaved(updated);
  }

  const choose = said.actions.length > 1;
  return (
    <Alert tone={said.tone}>
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 max-w-prose">
          <p className="font-semibold">{said.title}</p>
          <p>
            {said.text}
            <SourceLink source={bid.deadline?.source} />
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {said.actions.map((a, i) => (
            <Button
              key={a.take}
              variant={choose && i === 0 ? "primary" : "secondary"}
              disabled={action.busy}
              onClick={() => take(a.take)}
            >
              {a.label}
            </Button>
          ))}
        </div>
      </div>
      {action.error && <p className="mt-2 text-red-700">{action.error}</p>}
    </Alert>
  );
}
