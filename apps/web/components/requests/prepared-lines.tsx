import { Button, Input, Select } from "@/components/ui";
import {
  type AddedRow,
  PRICE_UNITS,
  addedErrors,
  addedTotal,
  emptyRow,
} from "@/lib/consultation";
import { formatCents } from "@/lib/format";
import { MINE } from "@/lib/requests";

const CAPTION = "mb-1 block text-xs text-slate-600";

/** The lines of a prepared quote: under each price, where it comes from; an empty box where the
 * company has none yet. */
export function PreparedLines({
  rows,
  onChange,
  checked,
}: {
  rows: AddedRow[];
  onChange: (rows: AddedRow[]) => void;
  /** « Valider » was pressed: what is wrong is said on its line. */
  checked: boolean;
}) {
  const errors = checked ? addedErrors(rows) : {};
  const set = (i: number, patch: Partial<AddedRow>) =>
    onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  return (
    <div className="space-y-3">
      <ul className="space-y-3">
        {rows.map((r, i) => (
          <li
            key={i}
            className={`rounded-md p-3 ring-1 ring-inset ${r.check ? "bg-amber-50 ring-amber-300" : "bg-slate-50 ring-slate-200"}`}
          >
            <Input
              aria-label={`Désignation de la ligne ${i + 1}`}
              className="font-semibold"
              value={r.label}
              maxLength={300}
              onChange={(e) => set(i, { label: e.target.value })}
            />
            <div className="mt-2 grid grid-cols-[4.5rem_minmax(0,1fr)_minmax(0,1fr)] items-end gap-2 @2xl/page:grid-cols-[6rem_9rem_9rem_minmax(0,1fr)]">
              <label>
                <span className={CAPTION}>Quantité</span>
                <Input
                  aria-label={`Quantité de la ligne ${i + 1}`}
                  inputMode="decimal"
                  value={r.quantity}
                  onChange={(e) => set(i, { quantity: e.target.value })}
                />
              </label>
              <label>
                <span className={CAPTION}>Unité</span>
                <Select
                  aria-label={`Unité de la ligne ${i + 1}`}
                  value={r.unit}
                  onChange={(e) => set(i, { unit: e.target.value })}
                >
                  {PRICE_UNITS.map((u) => (
                    <option key={u} value={u}>
                      {u}
                    </option>
                  ))}
                </Select>
              </label>
              <label>
                <span className={CAPTION}>Prix HT</span>
                <Input
                  aria-label={`Prix unitaire HT de la ligne ${i + 1}`}
                  inputMode="decimal"
                  placeholder="€"
                  value={r.price}
                  onChange={(e) =>
                    set(i, {
                      price: e.target.value,
                      note: MINE,
                      check: !e.target.value.trim(),
                    })
                  }
                />
              </label>
              <p className="col-span-3 text-right font-semibold tabular-nums @2xl/page:col-span-1 @2xl/page:py-2">
                {r.price.trim() ? formatCents(addedTotal([r])) : "—"}
              </p>
            </div>
            <p
              className={`mt-2 text-xs ${r.check ? "font-medium text-amber-900" : "text-slate-600"}`}
            >
              {r.note}
            </p>
            <div className="mt-1 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-slate-700">
              {r.note === MINE && r.price.trim() && (
                <label className="flex min-h-8 items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={r.keep}
                    onChange={(e) => set(i, { keep: e.target.checked })}
                  />
                  Garder dans ma liste de prix
                </label>
              )}
              <button
                type="button"
                className="min-h-8 text-red-700 underline"
                aria-label={`Retirer la ligne ${i + 1}`}
                onClick={() => onChange(rows.filter((_, j) => j !== i))}
              >
                Retirer
              </button>
              {errors[i] && (
                <span role="alert" className="font-medium text-red-700">
                  {errors[i]}
                </span>
              )}
            </div>
          </li>
        ))}
      </ul>
      <Button
        type="button"
        variant="secondary"
        onClick={() => onChange([...rows, { ...emptyRow(), note: MINE }])}
      >
        Ajouter une ligne
      </Button>
    </div>
  );
}
