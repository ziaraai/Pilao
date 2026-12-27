import { formatDate } from "@/lib/format";
import type { Tone } from "@/lib/labels";
import type { PastAward, PastAwards } from "@/lib/types";

/** The words of « Qui a gagné avant » (ADR-096): what public buyers published, never more. */

const SOON_DAYS = 400; // a contract is put out to tender again in its last year
const euros = new Intl.NumberFormat("fr-FR", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 0,
});
const whole = (cents: number) =>
  euros.format(cents / 100).replace(/\u202f|\u00a0/g, " ");

export function winnersText(a: PastAward): string {
  const names = a.winners.map((w) => w.name ?? `SIRET ${w.siret}`);
  if (names.length > 0) return names.join(" + ");
  return a.note ? "Résultat écrit dans l'avis" : "Titulaire non publié";
}

export function amountText(a: PastAward): {
  total: string | null;
  yearly: string | null;
} {
  if (a.published_amount_cents == null)
    return { total: a.note ? null : "Montant non publié", yearly: null };
  const total = `${whole(a.published_amount_cents)} HT`;
  return {
    total: a.ceiling ? `Jusqu'à ${total}` : total,
    yearly:
      a.published_yearly_cents == null
        ? null
        : `${whole(a.published_yearly_cents)} par an`,
  };
}

export function datedText(a: PastAward): string | null {
  if (!a.signed_on) return null;
  const on = formatDate(a.signed_on);
  return a.dated_by === "notice" ? `Avis publié le ${on}` : `Signé le ${on}`;
}

export function endsText(
  a: PastAward,
  now: Date,
): { text: string | null; tone: Tone; badge: string | null } {
  if (!a.ends_on)
    return {
      text: a.note ? null : "Durée non publiée",
      tone: "neutral",
      badge: null,
    };
  const days = (new Date(a.ends_on).getTime() - now.getTime()) / 86_400_000;
  const on = formatDate(a.ends_on);
  if (days < 0)
    return { text: `Fini vers le ${on}`, tone: "neutral", badge: "Terminé" };
  return days <= SOON_DAYS
    ? { text: `Finit vers le ${on}`, tone: "warning", badge: "Finit bientôt" }
    : { text: `Finit vers le ${on}`, tone: "info", badge: "En cours" };
}

export function titleText(a: PastAward): string {
  return a.lot && !/\blot\b/i.test(a.title)
    ? `Lot ${a.lot} : ${a.title}`
    : a.title;
}

const SOURCES: Record<PastAward["source"], string> = {
  decp: "Ministère de l'Économie",
  boamp: "BOAMP",
};
export const sourceText = (a: PastAward) => SOURCES[a.source];

export function remarks(found: PastAwards): string[] {
  const said: string[] = [];
  if (found.missing.length > 0)
    said.push(
      `Une source n'a pas répondu (${found.missing.map((m) => SOURCES[m]).join(", ")}) : la liste peut être incomplète.`,
    );
  else if (!found.buyer_known)
    said.push(
      "Cet acheteur n'est pas reconnu avec certitude : seuls les avis publiés à son nom sont lus.",
    );
  if ([...found.before, ...found.others].some((a) => a.ceiling))
    said.push(
      "« Jusqu'à » : le maximum que l'acheteur peut commander, pas ce qu'il a payé.",
    );
  return said;
}
