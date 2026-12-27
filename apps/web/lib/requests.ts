/**
 * The clients' requests (marketplace, ADR-095): the public page where a client writes a need and
 * compares the quotes, and the words shown to the companies that answer.
 */
import type { AddedRow } from "@/lib/consultation";
import { centsToInput, formatCents, formatDate } from "@/lib/format";
import type { Tone } from "@/lib/labels";
import { linkApi } from "@/lib/link-api";
import type {
  ClientRequest,
  CompanyRequest,
  PreparedLine,
  ReceivedOffer,
  RequestKind,
  RequestNeed,
  RequestOfferStatus,
  RequestPriority,
  RequestService,
} from "@/lib/types";

// ---------- the public routes ----------

const root = (token: string) => `/client-requests/${encodeURIComponent(token)}`;

export function requestApi(
  token: string,
  path = "",
  options: { method?: string; json?: unknown } = {},
): Promise<ClientRequest> {
  return linkApi<ClientRequest>(`${root(token)}${path}`, options);
}

export function writeRequest(
  text: string,
  files: File[],
  trial: string | null,
): Promise<{ token: string }> {
  const form = new FormData();
  form.set("text", text);
  if (trial) form.set("trial", trial);
  for (const file of files) form.append("files", file, file.name);
  return linkApi("/client-requests", { form });
}

export const REQUEST_FILES = {
  accept: ".pdf,.docx,.jpg,.jpeg,.png",
  most: 5,
  mb: 10,
};

/** What is wrong with the files picked, before anything is sent. */
export function filesProblem(
  files: Pick<File, "name" | "size">[],
): string | null {
  if (files.length > REQUEST_FILES.most)
    return `${REQUEST_FILES.most} fichiers au plus.`;
  const heavy = files.find((f) => f.size > REQUEST_FILES.mb * 2 ** 20);
  return heavy
    ? `${heavy.name} est trop lourd : ${REQUEST_FILES.mb} Mo au plus par fichier.`
    : null;
}

// ---------- what matters to the client ----------

export const PRIORITIES: { key: RequestPriority; label: string }[] = [
  { key: "price", label: "Le prix" },
  { key: "experience", label: "Des travaux similaires" },
  { key: "date", label: "Commencer à la date voulue" },
  { key: "distance", label: "Une entreprise proche" },
  { key: "papers", label: "Assurance et attestations" },
];
export const MOST_PRIORITIES = 3;

/** Touched again, a choice goes away; a fourth one is not taken. */
export function togglePriority(
  chosen: RequestPriority[],
  key: RequestPriority,
): RequestPriority[] {
  if (chosen.includes(key)) return chosen.filter((k) => k !== key);
  return chosen.length < MOST_PRIORITIES ? [...chosen, key] : chosen;
}

/** The bars of a quote: the client's choices first, in their order. */
export function sortedScores(
  offer: ReceivedOffer,
  chosen: RequestPriority[],
): ReceivedOffer["scores"] {
  const at = (key: RequestPriority) => {
    const i = chosen.indexOf(key);
    return i < 0 ? chosen.length : i;
  };
  return [...offer.scores].sort((a, b) => at(a.key) - at(b.key));
}

// ---------- the need, in words ----------

export const PER: {
  key: RequestService["per"];
  label: string;
  most: number;
}[] = [
  { key: "once", label: "une seule fois", most: 1 },
  { key: "week", label: "par semaine", most: 21 },
  { key: "month", label: "par mois", most: 31 },
  { key: "year", label: "par an", most: 366 },
];

export function serviceText(service: RequestService): string {
  if (service.per === "once") return service.label;
  const per = PER.find((p) => p.key === service.per)?.label ?? "";
  return `${service.label}, ${service.times} fois ${per}`;
}

export function placeText(need: RequestNeed): string | null {
  if (!need.city) return null;
  return need.postal_code ? `${need.city} (${need.postal_code})` : need.city;
}

/** What the companies cannot do without; empty when the need can leave. */
export function needMissing(
  need: RequestNeed,
): ("trade" | "place" | "services")[] {
  const out: ("trade" | "place" | "services")[] = [];
  if (!need.trade) out.push("trade");
  if (!need.city || !need.postal_code) out.push("place");
  if (!need.services.some((s) => s.label.trim())) out.push("services");
  return out;
}

/** What the client says of itself, and what the company reads. */
export const KINDS: { key: RequestKind; label: string; said: string }[] = [
  { key: "company", label: "Une entreprise", said: "entreprise" },
  {
    key: "public",
    label: "Une administration, une école",
    said: "administration ou école",
  },
  { key: "individual", label: "Un particulier", said: "particulier" },
];

export type Person = {
  kind: RequestKind | null;
  name: string;
  email: string;
  phone: string;
  address: string;
};

export function personErrors(p: Person): Partial<Record<keyof Person, string>> {
  const out: Partial<Record<keyof Person, string>> = {};
  if (!p.kind) out.kind = "Dites qui vous êtes.";
  if (p.name.trim().length < 2) out.name = "Écrivez votre nom.";
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(p.email.trim()))
    out.email = "Écrivez une adresse e-mail valide.";
  if (p.phone.trim() && !/^\+?[\d ().-]{6,20}$/.test(p.phone.trim()))
    out.phone = "Ce numéro n'est pas valide.";
  return out;
}

// ---------- the quotes received ----------

/** The amount read first: with VAT for a private person, who pays it; by the month on average
 * for a regular work. */
export function offerPrice(
  offer: ReceivedOffer,
  kind: RequestKind | null,
): { main: string; unit: string; detail: string } {
  const ttc = kind === "individual";
  const total = ttc ? offer.total_ttc_cents : offer.total_ht_cents;
  const tax = ttc ? "TTC" : "HT";
  const other = ttc
    ? `${formatCents(offer.total_ht_cents)} HT`
    : `${formatCents(offer.total_ttc_cents)} TTC`;
  if (offer.monthly_ht_cents === null)
    return { main: formatCents(total), unit: tax, detail: other };
  const monthly =
    ttc && offer.total_ht_cents
      ? Math.round(
          (offer.monthly_ht_cents * offer.total_ttc_cents) /
            offer.total_ht_cents,
        )
      : offer.monthly_ht_cents;
  return {
    main: formatCents(monthly),
    unit: `${tax} par mois en moyenne`,
    detail: `Devis : ${formatCents(offer.total_ht_cents)} HT, ${formatCents(offer.total_ttc_cents)} TTC`,
  };
}

/** « 2 devis reçus, 3 entreprises ont encore votre demande ». */
export function progressText(
  r: Pick<ClientRequest, "offers" | "asked" | "waiting">,
): string {
  const got = r.offers.length;
  const quotes = got === 0 ? "" : `${got} devis reçu${got > 1 ? "s" : ""}. `;
  if (r.asked === 0)
    return "Pilao cherche des entreprises près de chez vous. Vous recevrez un e-mail dès le premier devis.";
  if (r.waiting === 0)
    return got
      ? quotes.trim()
      : "Aucune entreprise ne répond pour le moment : Pilao en cherche d'autres.";
  return `${quotes}${
    r.waiting === 1
      ? "1 entreprise prépare sa réponse."
      : `${r.waiting} entreprises préparent leur réponse.`
  }`;
}

// ---------- the company's side ----------

export const OFFER_STATUS: Record<
  RequestOfferStatus,
  { label: string; tone: Tone }
> = {
  invited: { label: "À répondre", tone: "warning" },
  sending: { label: "Le devis part", tone: "info" },
  sent: { label: "Devis envoyé", tone: "info" },
  chosen: { label: "Accepté", tone: "ok" },
  not_chosen: { label: "Pas choisi", tone: "neutral" },
  refused: { label: "Refusé par le client", tone: "danger" },
  declined: { label: "Laissée à une autre", tone: "neutral" },
  expired: { label: "Délai passé", tone: "neutral" },
  ended: { label: "Demande terminée", tone: "neutral" },
};

/** « 2 jours », « 5 heures », « moins d'une heure »: what is left to answer. */
export function timeLeft(answerBy: string, now: Date): string | null {
  const hours = (new Date(answerBy).getTime() - now.getTime()) / 3_600_000;
  if (hours <= 0) return null;
  if (hours < 1) return "moins d'une heure";
  if (hours < 47)
    return `${Math.floor(hours)} heure${Math.floor(hours) > 1 ? "s" : ""}`;
  return `${Math.floor((hours + 1) / 24)} jours`; // three days, a minute later: still three
}

export const MINE = "Votre prix.";

/** The lines Pilao prepared, as the company changes them: where each price comes from under it,
 * an empty box where it has none. */
export function rowsFromPrepared(lines: PreparedLine[]): AddedRow[] {
  return lines.map((l) => ({
    label: l.label,
    unit: l.unit,
    quantity: l.quantity.replace(".", ","),
    price: centsToInput(l.price_cents),
    option: false,
    keep: false,
    note: l.source ?? "Vous n'avez pas encore de prix pour ce travail.",
    check: l.to_check || l.price_cents === null,
  }));
}

/** What the need says, line by line, for the company. */
export function needRows(
  r: CompanyRequest,
): { label: string; value: string }[] {
  const n = r.need;
  const rows: [string, string | null][] = [
    ["Métier", r.trade],
    ["Lieu", placeText(n)],
    [
      "Surface",
      n.surface_m2 ? `${n.surface_m2.toLocaleString("fr-FR")} m²` : null,
    ],
    ["Travaux", n.services.map(serviceText).join("\n")],
    ["Précisions", n.details.join("\n") || null],
    ["Horaires", n.schedule],
    ["Début souhaité", n.starts_on ? formatDate(n.starts_on) : null],
    [n.question?.text ?? "", n.answer],
  ];
  return rows.flatMap(([label, value]) =>
    label && value ? [{ label, value }] : [],
  );
}

/** « à 7 km », « dans votre ville ». */
export function kmText(km: number | null): string | null {
  if (km === null) return null;
  return km < 1 ? "dans votre ville" : `à ${Math.round(km)}\u00a0km`;
}

export function ordinal(place: number): string {
  return place === 1 ? "1er" : `${place}e`;
}
