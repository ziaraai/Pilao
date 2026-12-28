/**
 * The lines of the profile's lists (US-1.3, ADR-099): turned into the fields of a form and back,
 * told in one line, and the ones that live in the CRM (changed there, never here).
 */

import { centsToInput, formatCents, parseEuros } from "./format";
import type { Origin } from "./types";

export type ColumnType =
  "text" | "number" | "date" | "euros" | "choice" | "check" | "area" | "file";

export type ProfileColumn = {
  key: string;
  label: string;
  type?: ColumnType;
  /** `choice`: what is sent, and the words shown. */
  choices?: Record<string, string>;
  required?: boolean;
  placeholder?: string;
  hint?: string;
  /** What the line says of it; without it the value itself, `false`: nothing. */
  tell?: ((value: string | number) => string) | false;
  /** Only for the accounts that see the prices (ADR-066). */
  prices?: true;
};

type Item = Record<string, unknown>;

/** What a line holds, as the text of its fields. */
export function draftOf(
  item: Item,
  columns: ProfileColumn[],
): Record<string, string> {
  return Object.fromEntries(
    columns.map((c) => {
      const v = item[c.key];
      if (c.type === "check") return [c.key, v ? "yes" : ""];
      if (c.type === "euros") return [c.key, centsToInput(v as number | null)];
      return [c.key, v == null ? "" : String(v)];
    }),
  );
}

export function emptyDraft(columns: ProfileColumn[]): Record<string, string> {
  return Object.fromEntries(
    columns.map((c) => [
      c.key,
      // a required choice starts on its first answer, as the list shows it
      c.type === "choice" && c.required
        ? (Object.keys(c.choices ?? {})[0] ?? "")
        : "",
    ]),
  );
}

/** What was typed, as the API reads it: trimmed, numbers as numbers, empty as null. */
export function payloadOf(
  draft: Record<string, string>,
  columns: ProfileColumn[],
): Record<string, string | number | boolean | null> {
  return Object.fromEntries(
    columns.map((c) => {
      const text = (draft[c.key] ?? "").trim();
      if (c.type === "check") return [c.key, text !== ""];
      if (text === "") return [c.key, null];
      if (c.type === "euros") return [c.key, parseEuros(text)];
      return [c.key, c.type === "number" ? Number(text) : text];
    }),
  );
}

/** What stops the line from being saved: an obligatory field left empty, or an amount that
 * cannot be read (said, never sent as « nothing »). */
export function unreadable(
  draft: Record<string, string>,
  columns: ProfileColumn[],
): string | null {
  const empty = columns.find(
    (c) => c.required && (draft[c.key] ?? "").trim() === "",
  );
  if (empty)
    return `${empty.label} : ${empty.type === "choice" ? "choisissez une réponse." : "à remplir."}`;
  const wrong = columns.find(
    (c) =>
      c.type === "euros" &&
      (draft[c.key] ?? "").trim() !== "" &&
      parseEuros(draft[c.key]) === null,
  );
  return wrong
    ? `${wrong.label} : écrivez un montant, par exemple 85 000.`
    : null;
}

/** The line under the title: what is given, nothing of what is not. The first column is the
 * title; a file and a ticked box have their own place in the row. */
export function detailsOf(item: Item, columns: ProfileColumn[]): string[] {
  const said = columns.slice(1).flatMap((c) => {
    const v = item[c.key];
    if (v == null || v === "" || c.tell === false) return [];
    if (c.type === "file" || c.type === "check") return [];
    if (c.type === "euros") return [`${formatCents(v as number)} HT`];
    if (c.type === "choice" && !c.tell) return [c.choices?.[String(v)] ?? ""];
    return [c.tell ? c.tell(v as string | number) : String(v)];
  });
  return [...new Set(said)]; // a role and a post may be the same words
}

export type Held = {
  label: string;
  href: string;
  /** The link to where the line is changed; null: it is changed here. */
  change: string | null;
  /** What the CRM holds of the line: all of it, its count only, or nothing. */
  fields: "all" | "count" | "none";
};

const FROM: Record<Origin, Held> = {
  stock: {
    label: "Stock",
    href: "/crm/stock",
    change: "Changer dans le stock",
    fields: "all",
  },
  team: {
    label: "Équipe",
    href: "/crm/equipe",
    change: "Changer dans l'équipe",
    fields: "count",
  },
  contract: {
    label: "Contrat",
    href: "/crm/contrats?filtre=tous",
    change: null,
    fields: "none",
  },
  project: {
    label: "Chantier",
    href: "/crm/chantiers?filtre=tous",
    change: null,
    fields: "none",
  },
};

/** Where a line of the CRM is changed; without the module, it is the profile's own. */
export function heldElsewhere(
  item: { origin?: Origin | null },
  crm: boolean,
): Held | null {
  return crm && item.origin ? FROM[item.origin] : null;
}

// what the team of the CRM counts by itself
const COUNTED = ["qualification", "count", "status"];

/** The fields of the form: without the amounts for an account that does not see them, and
 * without what the CRM holds. */
export function fieldsFor(
  columns: ProfileColumn[],
  { prices, held = null }: { prices: boolean; held?: Held | null },
): ProfileColumn[] {
  if (held?.fields === "all") return [];
  return columns.filter(
    (c) =>
      (prices || !c.prices) &&
      (held?.fields !== "count" || !COUNTED.includes(c.key)),
  );
}
