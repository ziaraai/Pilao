/**
 * « Devis et factures » (ADR-090): how the numbers are written, seen while typing. The server
 * is the authority (`app/domain/numbering.py`); this file writes the same thing.
 */
import type { DocumentSettings, SeriesKey } from "./types";

export type NumberForm = Pick<
  DocumentSettings,
  "number_year" | "number_digits" | "number_separator"
>;

export const SERIES: { key: SeriesKey; label: string; next: string }[] = [
  { key: "quote", label: "Devis", next: "Prochain devis" },
  { key: "invoice", label: "Factures", next: "Prochaine facture" },
  { key: "credit", label: "Avoirs", next: "Prochain avoir" },
  { key: "order", label: "Bons de commande", next: "Prochain bon" },
  { key: "contract", label: "Contrats", next: "Prochain contrat" },
];

export const TEMPLATES: {
  key: DocumentSettings["template"];
  label: string;
  text: string;
}[] = [
  {
    key: "classique",
    label: "Classique",
    text: "Le tableau quadrillé des devis du bâtiment et du nettoyage.",
  },
  {
    key: "moderne",
    label: "Moderne",
    text: "Un bandeau à votre couleur, des lignes claires.",
  },
  {
    key: "epure",
    label: "Épuré",
    text: "Peu de traits, votre logo et vos chiffres en avant.",
  },
];

/** « D-2027-0012 »: the prefix, the year and the counter, as the server writes them. */
export function writeNumber(
  form: NumberForm,
  prefix: string,
  year: number,
  seq: number,
): string {
  const shown =
    form.number_year === "none"
      ? ""
      : form.number_year === "yy"
        ? String(year % 100).padStart(2, "0")
        : String(year);
  return [prefix, shown, String(seq).padStart(form.number_digits, "0")]
    .filter(Boolean)
    .join(form.number_separator);
}

/** Why this prefix cannot be used; null when it can. */
export function prefixProblem(prefix: string, form: NumberForm): string | null {
  const p = prefix.trim().toUpperCase();
  if (!/^[A-Z0-9.-]{0,10}$/.test(p)) return "10 lettres ou chiffres au plus.";
  if (!p && form.number_year === "none")
    return "Sans préfixe, gardez l'année dans le numéro.";
  if (!form.number_separator && /\d$/.test(p))
    return "Sans tiret, le préfixe ne peut pas finir par un chiffre.";
  return null;
}

/** A counter as typed: a whole number, null when it is not one. */
export function counter(text: string): number | null {
  const t = text.trim();
  return /^\d{1,7}$/.test(t) && Number(t) > 0 ? Number(t) : null;
}

/** The format of the numbers, in one choice: each is shown by an example. */
export const NUMBER_FORMS: NumberForm[] = (
  ["yyyy", "yy", "none"] as const
).flatMap((number_year) =>
  (["-", ""] as const).map((number_separator) => ({
    number_year,
    number_separator,
    number_digits: 4,
  })),
);

export function formKey(form: NumberForm): string {
  return `${form.number_year}|${form.number_separator}`;
}
