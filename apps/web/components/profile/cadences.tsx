"use client";

import { useState } from "react";

import { Alert, Button, Card, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { decimalText } from "@/lib/prices";
import {
  type CadenceRow,
  cadenceErrors,
  cadencesFromRows,
  KIND_SUGGESTIONS,
  MAX_CADENCES,
} from "@/lib/surfaces";
import type { Cadence } from "@/lib/types";

const EMPTY: CadenceRow = { name: "", rate: "" };

/**
 * « Mes cadences » (ADR-062): the m² one person cleans in an hour, by type of room. With them
 * Pilao turns the surfaces of a DCE into hours to check. Pilao suggests names, never a figure.
 */
export function CadencesCard() {
  const cadences = useApi<Cadence[]>("/profile/cadences");
  if (cadences.error) return <Alert tone="danger">{cadences.error}</Alert>;
  if (!cadences.data) return null;
  return (
    <Card title="Mes cadences" color="brand" icon="profile" id="cadences">
      {/* built once from the list read: saving must not remount it */}
      <CadencesForm cadences={cadences.data} onSaved={cadences.setData} />
    </Card>
  );
}

function CadencesForm({
  cadences,
  onSaved,
}: {
  cadences: Cadence[];
  onSaved: (c: Cadence[]) => void;
}) {
  const [rows, setRows] = useState<CadenceRow[]>(
    cadences.length
      ? cadences.map((c) => ({
          name: c.name,
          rate: decimalText(c.m2_per_hour),
        }))
      : [EMPTY],
  );
  const [errors, setErrors] = useState<Record<number, string>>({});
  const [saved, setSaved] = useState(false);
  const save = useAction();

  const set = (i: number, patch: Partial<CadenceRow>) => {
    setSaved(false);
    setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  };

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const found = cadenceErrors(rows);
    setErrors(found);
    if (Object.keys(found).length) return;
    const next = await save.run(() =>
      api<Cadence[]>("/profile/cadences", {
        method: "PUT",
        json: { cadences: cadencesFromRows(rows) },
      }),
    );
    if (next) {
      setSaved(true);
      onSaved(next);
    }
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-3">
      <p className="text-sm text-slate-700">
        Combien de m² une personne nettoie en une heure, par type de local. Avec
        vos cadences et les surfaces du DCE, Pilao vous propose des heures dans
        l&apos;onglet « Prix » d&apos;un dossier ; vous les vérifiez. Pilao ne
        propose jamais une cadence à votre place.
      </p>
      <datalist id="cadence-kinds">
        {KIND_SUGGESTIONS.map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
      <ul className="space-y-2">
        {rows.map((r, i) => (
          <li
            key={i}
            className="grid grid-cols-[1fr_7rem_auto] items-center gap-2"
          >
            <Input
              aria-label={`Type de local ${i + 1}`}
              list="cadence-kinds"
              maxLength={80}
              placeholder="ex. Bureaux"
              value={r.name}
              onChange={(e) => set(i, { name: e.target.value })}
            />
            <Input
              aria-label={`m² par heure du type ${i + 1}`}
              inputMode="decimal"
              placeholder="m²/h"
              className="text-right"
              value={r.rate}
              onChange={(e) => set(i, { rate: e.target.value })}
            />
            <Button
              type="button"
              variant="secondary"
              aria-label={`Retirer le type ${i + 1}`}
              onClick={() => {
                setSaved(false);
                setErrors({});
                setRows(rows.filter((_, j) => j !== i));
              }}
            >
              Retirer
            </Button>
            {errors[i] && (
              <p className="col-span-3 text-xs text-red-700">{errors[i]}</p>
            )}
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="button"
          variant="secondary"
          onClick={() => setRows([...rows, EMPTY])}
          disabled={rows.length >= MAX_CADENCES}
        >
          Ajouter un type de local
        </Button>
        <Button type="submit" busy={save.busy}>
          Enregistrer les cadences
        </Button>
        {saved && (
          <span role="status" className="text-sm text-emerald-700">
            Cadences enregistrées.
          </span>
        )}
      </div>
      {save.error && <Alert tone="danger">{save.error}</Alert>}
    </form>
  );
}
