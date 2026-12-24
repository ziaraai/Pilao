/** « Importer un devis » (ADR-080): what is sent, what is checked, what is saved. */
import { type AddedRow, addedFromRows, addedTotal } from "@/lib/consultation";
import { formatCents } from "@/lib/format";
import { isPhoto } from "@/lib/photos";
import type {
  ClientKind,
  FoundClient,
  ImportNote,
  LostReason,
  QuoteFound,
  QuoteStage,
} from "@/lib/types";

export const IMPORT_ACCEPT =
  ".xlsx,.xls,.ods,.pdf,.docx,.doc,.odt,.jpg,.jpeg,.png,.heic,.heif,.webp,image/*";

/** The quotes in what was dropped: the photos together are the pages of one quote, every
 * other file is a quote. */
export function quotesIn<F extends { name: string; type: string }>(
  files: F[],
): F[][] {
  const photos = files.filter(isPhoto);
  const others = files.filter((f) => !isPhoto(f)).map((f) => [f]);
  return photos.length > 0 ? [photos, ...others] : others;
}

const PUBLIC =
  /^(mairie|ville|commune|communaut[ée]|m[ée]tropole|d[ée]partement|r[ée]gion|conseil (d[ée]partemental|r[ée]gional)|pr[ée]fecture|minist[èe]re|coll[èe]ge|lyc[ée]e|[ée]cole|universit[ée]|centre hospitalier|h[ôo]pital|chu|ccas|sivom|sivu|syndicat (mixte|intercommunal))\b/i;
const PERSON = /^(m\.|mr\b|mme\b|mlle\b|monsieur\b|madame\b)/i;

/** The kind of a client from its name: proposed, the company changes it. */
export function kindOf(client: FoundClient): ClientKind {
  const name = (client.name ?? "").trim();
  if (PUBLIC.test(name)) return "public";
  if (!client.siret && PERSON.test(name)) return "individual";
  return "company";
}

/** What to check on a field; « lines.2 » is told with its line. */
export function notesOn(notes: ImportNote[], on: string): string | null {
  const texts = notes.filter((n) => n.on === on).map((n) => n.text);
  return texts.length ? texts.join(" ") : null;
}

/** What to check on the lines, « Ligne 2 : … ». */
export function lineNotes(notes: ImportNote[]): string[] {
  return notes
    .filter((n) => n.on.startsWith("lines."))
    .map((n) => `Ligne ${Number(n.on.slice(6)) + 1} : ${n.text}`);
}

export type TotalCheck = { ok: boolean; text: string };

/** The lines as they stand against the total written on the quote; null: none was written. */
export function totalCheck(
  rows: AddedRow[],
  vatBp: number,
  found: Pick<QuoteFound, "written_ht_cents" | "written_ttc_cents">,
): TotalCheck | null {
  const ht = addedTotal(rows);
  if (found.written_ht_cents != null) {
    const gap = Math.abs(ht - found.written_ht_cents);
    return gap <= Math.max(2, rows.length)
      ? { ok: true, text: `Total juste : ${formatCents(ht)} HT.` }
      : {
          ok: false,
          text: `Les lignes font ${formatCents(ht)} HT, le devis écrit ${formatCents(found.written_ht_cents)} HT.`,
        };
  }
  if (found.written_ttc_cents == null) return null;
  const ttc = ht + Math.round((ht * vatBp) / 10_000);
  return Math.abs(ttc - found.written_ttc_cents) <= Math.max(3, rows.length)
    ? { ok: true, text: `Total juste : ${formatCents(ttc)} TTC.` }
    : {
        ok: false,
        text: `Les lignes font ${formatCents(ttc)} TTC, le devis écrit ${formatCents(found.written_ttc_cents)} TTC.`,
      };
}

export type ClientDraft = {
  kind: ClientKind;
  name: string;
  siret: string;
  address_line: string;
  postal_code: string;
  city: string;
  email: string;
  phone: string;
};

export function clientDraft(client: FoundClient): ClientDraft {
  return {
    kind: kindOf(client),
    name: client.name ?? "",
    siret: client.siret ?? "",
    address_line: client.address_line ?? "",
    postal_code: client.postal_code ?? "",
    city: client.city ?? "",
    email: client.email ?? "",
    phone: client.phone ?? "",
  };
}

export type ImportDraft = {
  /** A client of the CRM; "": the one of the quote is created. */
  clientId: string;
  client: ClientDraft;
  contact: string;
  site: string;
  title: string;
  number: string;
  issuedOn: string;
  validity: string;
  vatBp: number;
  rows: AddedRow[];
  globalPrice: boolean;
  stage: QuoteStage;
  lostReason: LostReason | "";
};

/** Why the quote cannot be saved yet, its lines apart; null when it can. */
export function draftProblem(d: ImportDraft, today: string): string | null {
  if (!d.clientId && !d.client.name.trim()) return "Indiquez le client.";
  if (!d.title.trim()) return "Écrivez l'objet du devis.";
  if (!d.issuedOn) return "Indiquez la date du devis.";
  if (d.issuedOn > today) return "La date du devis est dans le futur.";
  const days = Number(d.validity);
  if (!Number.isInteger(days) || days < 1 || days > 365)
    return "Validité : un nombre de jours entre 1 et 365.";
  if (d.stage === "lost" && !d.lostReason)
    return "Indiquez pourquoi le devis est perdu.";
  return null;
}

/** What is sent to the server. For a client the CRM has, what the quote says of it only
 * fills its empty fields. */
export function importBody(d: ImportDraft) {
  const { name, siret, ...rest } = d.client;
  return {
    client_id: d.clientId || null,
    client: name.trim()
      ? { ...rest, name: name.trim(), siret: siret.replace(/\s/g, "") || null }
      : null,
    contact_name: d.contact.trim() || null,
    site_address: d.site.trim() || null,
    title: d.title.trim(),
    number: d.number.trim() || null,
    issued_on: d.issuedOn,
    validity_days: Number(d.validity),
    vat_bp: d.vatBp,
    lines: addedFromRows(d.rows),
    global_price: d.globalPrice,
    stage: d.stage,
    lost_reason: d.stage === "lost" ? d.lostReason || null : null,
  };
}

/** « Syndic Les Tilleuls, n° EG-2025-041, 430,00 € HT ». */
export function importLine(found: QuoteFound | null): string {
  if (!found) return "";
  return [
    found.client.name,
    found.number && `n° ${found.number}`,
    found.lines.length > 0 && `${formatCents(found.total_ht_cents)} HT`,
  ]
    .filter(Boolean)
    .join(", ");
}
