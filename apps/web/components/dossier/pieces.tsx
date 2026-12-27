"use client";

import Link from "next/link";
import { useState } from "react";

import { useSeesPrices } from "@/components/prices-only";
import { Alert, Badge, Button, buttonClass, Card } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import type { TabId } from "@/lib/dossier";
import {
  fillable,
  fillPath,
  partAction,
  PIECE_STATE,
  piecesSummary,
  rowKey,
  shownLabel,
  stateLabel,
} from "@/lib/pieces";
import type { PiecePart, RequiredPiece } from "@/lib/types";

const small = "px-2.5 py-1 text-xs";

/** The pieces the RC asks for, where each one stands, and one button to go on (ADR-098). */
export function RequiredPieces({
  bidId,
  pieces,
  onRow,
  onStep,
  onFilled,
}: {
  bidId: string;
  pieces: RequiredPiece[];
  /** Opens the document lower in the page, where it is completed. */
  onRow: (key: string) => void;
  onStep: (step: TabId) => void;
  /** Written: the one asked for, or none when several were. */
  onFilled: (part?: PiecePart) => void;
}) {
  const [busy, setBusy] = useState<string | null>(null); // the row being filled, or « all »
  const [failed, setFailed] = useState<string[]>([]);
  const todo = fillable(pieces);

  async function fill(parts: PiecePart[], which: string) {
    setBusy(which);
    const refused: string[] = [];
    for (const part of parts) {
      try {
        await api(fillPath(bidId, part), { method: "POST" });
      } catch (err) {
        refused.push(`${part.label} : ${errorMessage(err)}`);
      }
    }
    setFailed(refused);
    setBusy(null);
    onFilled(parts.length === 1 && !refused.length ? parts[0] : undefined);
  }

  return (
    <Card
      title="Pièces demandées par le règlement"
      color="blue"
      id="pieces-demandees"
      actions={
        todo.length > 1 && (
          <Button busy={busy === "all"} onClick={() => fill(todo, "all")}>
            Remplir les {todo.length} documents
          </Button>
        )
      }
    >
      <p className="mb-2 text-sm text-slate-600">{piecesSummary(pieces)}</p>
      {failed.map((text) => (
        <Alert key={text} tone="danger">
          {text}
        </Alert>
      ))}
      <ul
        aria-label="Pièces demandées"
        className="divide-y divide-slate-200 text-sm"
      >
        {pieces.map((piece, i) => (
          <li
            key={i}
            className="grid gap-x-6 gap-y-1.5 py-3 @2xl/page:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]"
          >
            <p className="font-medium text-slate-900">
              {piece.name}
              <span className="block text-xs font-normal text-slate-500 first-letter:uppercase">
                {piece.phase}
              </span>
            </p>
            <ul className="space-y-2">
              {piece.parts.map((part, k) => (
                <PartRow
                  key={k}
                  part={part}
                  label={shownLabel(piece, part)}
                  busy={busy !== null && busy === rowKey(part)}
                  locked={busy !== null}
                  onFill={() => fill([part], rowKey(part))}
                  onRow={onRow}
                  onStep={onStep}
                />
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function PartRow({
  part,
  label,
  busy,
  locked,
  onFill,
  onRow,
  onStep,
}: {
  part: PiecePart;
  label: string | null;
  busy: boolean;
  locked: boolean;
  onFill: () => void;
  onRow: (key: string) => void;
  onStep: (step: TabId) => void;
}) {
  const action = partAction(part, useSeesPrices());
  return (
    <li className="flex flex-wrap items-start gap-x-3 gap-y-1">
      <div className="min-w-40 flex-1 space-y-0.5">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <Badge tone={PIECE_STATE[part.state].tone}>{stateLabel(part)}</Badge>
          {label && (
            <span className="min-w-0 break-words text-slate-800">{label}</span>
          )}
        </p>
        {part.detail && <p className="text-xs text-slate-600">{part.detail}</p>}
      </div>
      {action?.href ? (
        <Link
          href={action.href}
          aria-label={`${action.label} : ${part.label}`}
          className={buttonClass("secondary", small)}
        >
          {action.label}
        </Link>
      ) : (
        action && (
          <Button
            variant="secondary"
            className={small}
            busy={busy}
            disabled={locked}
            aria-label={`${action.label} : ${part.label}`}
            onClick={() => {
              if (action.fill) onFill();
              else if (action.step) onStep(action.step);
              else if (action.row) onRow(action.row);
            }}
          >
            {action.label}
          </Button>
        )
      )}
    </li>
  );
}
