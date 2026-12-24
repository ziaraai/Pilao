"use client";

import { Button, Input, Select } from "@/components/ui";
import {
  type AddedRow,
  PRICE_UNITS,
  addedErrors,
  addedTotal,
  emptyRow,
  rowFromService,
  withUnit,
} from "@/lib/consultation";
import { formatCents } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Service } from "@/lib/types";

/**
 * The lines the company adds to its quote (30/11): a forfait, a service the client's file
 * does not have. Without a price file they make the whole quote (devis forfaitaire). A line
 * can be filled from « Ma liste de prix », and kept in it.
 */
export function AddedLines({
  rows,
  onChange,
  lumpSum,
  withCost = false,
  hourlyRateCents = null,
  hint,
}: {
  rows: AddedRow[];
  onChange: (rows: AddedRow[]) => void;
  /** No price file: these lines are the whole quote. */
  lumpSum: boolean;
  /** CRM: a unit cost per line, for the margin (never on the document). */
  withCost?: boolean;
  /** The profile's hourly rate: proposed as the price of a line counted in hours. */
  hourlyRateCents?: number | null;
  /** Said above the lines, in place of the usual words. */
  hint?: string;
}) {
  const services = useApi<Service[]>("/profile/services");
  const errors = addedErrors(rows);
  const total = addedTotal(rows);
  const set = (i: number, patch: Partial<AddedRow>) =>
    onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  return (
    <section className="space-y-2" aria-labelledby="added-lines-title">
      <h3
        id="added-lines-title"
        className="text-sm font-semibold text-slate-900"
      >
        {lumpSum ? "Lignes du devis" : "Lignes ajoutées au devis"}
      </h3>
      <p className="text-xs text-slate-600">
        {hint ??
          (lumpSum
            ? "Pas de fichier de prix : écrivez les prestations de votre devis (un forfait, des quantités)."
            : "Une prestation que le fichier du client n'a pas : elle s'ajoute sous « Prestations complémentaires ».")}
      </p>
      {rows.length > 0 && (
        <ul className="space-y-2">
          {rows.map((r, i) => (
            <li
              key={i}
              className="rounded-md bg-slate-50 p-3 ring-1 ring-inset ring-slate-200"
            >
              <div
                className={`grid gap-2 ${withCost ? "@2xl/page:grid-cols-[minmax(0,1fr)_7rem_6rem_8rem_8rem]" : "@2xl/page:grid-cols-[minmax(0,1fr)_7rem_6rem_8rem]"}`}
              >
                <Input
                  aria-label={`Désignation de la ligne ${i + 1}`}
                  value={r.label}
                  maxLength={300}
                  placeholder="ex. Nettoyage de fin de chantier"
                  onChange={(e) => set(i, { label: e.target.value })}
                />
                <Select
                  aria-label={`Unité de la ligne ${i + 1}`}
                  value={r.unit}
                  onChange={(e) =>
                    onChange(
                      rows.map((x, j) =>
                        j === i
                          ? withUnit(x, e.target.value, hourlyRateCents)
                          : x,
                      ),
                    )
                  }
                >
                  {PRICE_UNITS.map((u) => (
                    <option key={u} value={u}>
                      {u}
                    </option>
                  ))}
                </Select>
                <Input
                  aria-label={`Quantité de la ligne ${i + 1}`}
                  inputMode="decimal"
                  value={r.quantity}
                  placeholder="1"
                  onChange={(e) => set(i, { quantity: e.target.value })}
                />
                <Input
                  aria-label={`Prix unitaire HT de la ligne ${i + 1}`}
                  inputMode="decimal"
                  value={r.price}
                  placeholder="€ HT"
                  onChange={(e) => set(i, { price: e.target.value })}
                />
                {withCost && (
                  <Input
                    aria-label={`Coût unitaire HT de la ligne ${i + 1}`}
                    inputMode="decimal"
                    value={r.cost ?? ""}
                    placeholder={
                      r.unit === "heure" ? "coût horaire" : "coût € HT"
                    }
                    title="Votre coût de revient : il sert à la marge et n'apparaît jamais sur le devis."
                    onChange={(e) => set(i, { cost: e.target.value })}
                  />
                )}
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-slate-700">
                <label className="flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={r.option}
                    onChange={(e) => set(i, { option: e.target.checked })}
                  />
                  Option (hors total)
                </label>
                <label className="flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={r.keep}
                    onChange={(e) => set(i, { keep: e.target.checked })}
                  />
                  Garder dans ma liste de prix
                </label>
                <button
                  type="button"
                  className="text-red-700 underline"
                  aria-label={`Retirer la ligne ${i + 1}`}
                  onClick={() => onChange(rows.filter((_, j) => j !== i))}
                >
                  Retirer
                </button>
                {errors[i] && <span className="text-red-700">{errors[i]}</span>}
              </div>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant="secondary"
          onClick={() => onChange([...rows, emptyRow()])}
        >
          Ajouter une ligne
        </Button>
        {(services.data?.length ?? 0) > 0 && (
          <Select
            aria-label="Ajouter depuis ma liste de prix"
            value=""
            className="max-w-[min(20rem,100%)]"
            onChange={(e) => {
              const s = services.data?.find((x) => x.id === e.target.value);
              if (s) onChange([...rows, rowFromService(s)]);
            }}
          >
            <option value="">Depuis ma liste de prix…</option>
            {services.data?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.unit}, {formatCents(s.price_cents)})
              </option>
            ))}
          </Select>
        )}
        {total > 0 && (
          <span className="text-sm text-slate-700">
            Lignes ajoutées : <strong>{formatCents(total)} HT</strong>
          </span>
        )}
      </div>
    </section>
  );
}
