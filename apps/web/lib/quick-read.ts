/** « Remplir sans taper » (ADR-101): a photo or a file fills a line of the profile. */
import {
  EQUIPMENT_COLUMNS,
  PERSON_COLUMNS,
  PRODUCT_COLUMNS,
} from "./profile-columns";
import type { ProfileColumn } from "./profile-lists";
import { quotesIn } from "./quote-import";
import type { ProfileRead, ReadKind } from "./types";

export const READ_ACCEPT =
  ".pdf,.docx,.doc,.odt,.jpg,.jpeg,.png,.heic,.heif,.webp,image/*";

export const READS: Record<
  ReadKind,
  {
    path: string;
    columns: ProfileColumn[];
    /** The button that opens the drop zone, and its words. */
    button: string;
    title: string;
    hint: string;
    /** « Ajouter comme nouveau matériel ». */
    another: string;
  }
> = {
  equipment: {
    path: "/profile/equipment",
    columns: EQUIPMENT_COLUMNS,
    button: "Photographier la plaque",
    title: "La plaque de la machine, ou sa fiche",
    hint: "Une photo ou un fichier par machine. Pilao propose la marque, le modèle et le bruit.",
    another: "C'est une autre machine",
  },
  product: {
    path: "/profile/products",
    columns: PRODUCT_COLUMNS,
    button: "Lire une fiche ou une étiquette",
    title: "La fiche de sécurité, ou l'étiquette",
    hint: "Un fichier par produit, plusieurs à la fois. La fiche reste jointe au produit.",
    another: "C'est un autre produit",
  },
  person: {
    path: "/profile/people",
    columns: PERSON_COLUMNS,
    button: "Lire un CV",
    title: "Le CV",
    hint: "PDF, Word ou photos des pages. Jamais d'adresse, de téléphone ni de date de naissance.",
    another: "C'est une autre personne",
  },
};

/** One machine or one product per file; the photos of a CV are its pages. */
export function readsIn<F extends { name: string; type: string }>(
  kind: ReadKind,
  files: F[],
): F[][] {
  return kind === "person" ? quotesIn(files) : files.map((f) => [f]);
}

/** What the form starts from: the line it completes, or what the file says. */
export function startOf(
  read: ProfileRead,
  completing: boolean,
): Record<string, unknown> {
  return completing && read.same ? read.same.values : read.values;
}

/** What to check, by field; « file » is about the whole of it. */
export function notesFor(
  read: ProfileRead,
  completing: boolean,
): Record<string, string> {
  const notes = completing && read.same ? read.same.notes : read.notes;
  const out: Record<string, string> = {};
  for (const n of notes)
    out[n.on] = [out[n.on], n.text].filter(Boolean).join(" ");
  return out;
}

export function stateText(read: ProfileRead): string {
  if (read.status === "reading") return `Lecture de ${read.filename}…`;
  if (read.status === "error") return `${read.filename} : ${read.error}`;
  return String(read.values.name ?? "") || read.filename;
}

const plain = (text: string) =>
  text.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
/** The last sheet replaces the former one, with its date. */
const LATEST = ["sheet_file_id", "sheet_date"];

/** An article of the stock, its holes filled from a file: what is typed already stays, and
 * what the file says instead is told beside it. */
export function filledIn<T extends Record<string, string>>(
  typed: T,
  read: ProfileRead,
): { values: T; notes: Record<string, string> } {
  const said = (key: string) => {
    const v = read.values[key];
    return v == null ? "" : String(v);
  };
  const differs = (key: string) =>
    typed[key] !== "" &&
    said(key) !== "" &&
    !LATEST.includes(key) &&
    key !== "name" &&
    plain(typed[key]) !== plain(said(key));
  const values = Object.fromEntries(
    Object.entries(typed).map(([key, now]) => [
      key,
      said(key) && (now === "" || LATEST.includes(key)) ? said(key) : now,
    ]),
  ) as T;
  const notes = Object.fromEntries(
    Object.entries(notesFor(read, false)).filter(
      ([on]) => on === "file" || (on in typed && typed[on] === ""),
    ),
  );
  for (const key of Object.keys(typed))
    if (differs(key)) notes[key] = `Le fichier dit : ${said(key)}.`;
  return { values, notes };
}
