/**
 * The « Réglages » screen of the administration (lot 5, ADR-044): wording only, the API
 * decides (catalogue, trial, key check).
 */

import type {
  AdminBalance,
  AdminDceMail,
  AdminDceRobot,
  AdminLive,
  AdminLiveLast,
  AdminLiveVoice,
  AdminVoice,
} from "./types";
import { formatDateTimeShort } from "./format";

/** A price in euros per million tokens, e.g. « 0,086 € »; « — » when unknown. */
export function eur(n: number | null): string {
  if (n === null) return "—";
  return `${n.toLocaleString("fr-FR", { maximumFractionDigits: 4 })} €`;
}

/** OpenRouter's credit, in the account's own currency. */
export function dollars(n: number): string {
  return `${n.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} $`;
}

/** « 84 000 crédits sur 100 000 », « 3,68 $ sur 5,00 $ ». */
export function balanceLeft(b: AdminBalance): string {
  const [left, total] = [b.left ?? 0, b.total ?? 0];
  if (b.unit === "usd") return `${dollars(left)} sur ${dollars(total)}`;
  const word = left > 1 ? "crédits" : "crédit";
  return `${left.toLocaleString("fr-FR")} ${word} sur ${total.toLocaleString("fr-FR")}`;
}

/** Time to top up: 5 $ left at OpenRouter (a few big dossiers), a tenth of a month's credits. */
export function isLow(b: AdminBalance): boolean {
  if (b.left === null || b.total === null) return false;
  return b.unit === "usd" ? b.left < 5 : b.left < b.total / 10;
}

function fold(text: string): string {
  return text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

/** The search of the model picker: on the name and the identifier, without case or accents. */
export function matches(
  m: { id: string; name: string },
  query: string,
): boolean {
  const q = fold(query.trim());
  return !q || fold(m.name).includes(q) || fold(m.id).includes(q);
}

export function originLabel(source: "admin" | "server" | "none"): string {
  if (source === "admin") return "réglé ici";
  if (source === "server") return "valeur du serveur";
  return "aucune";
}

/** The DCE robot's line in « Réglages » (spec « Récupération des DCE », § 4.5). */
/** The DCE mailbox in one line (ADR-055). */
export function mailboxSummary(box: AdminDceMail): string {
  if (!box.enabled)
    return box.password_source === "none"
      ? "Coupée — mot de passe de la boîte à enregistrer"
      : "Coupée — l'adresse n'est pas montrée aux clients";
  const n = box.received_24h;
  const received = `${n} e-mail${n > 1 ? "s" : ""} reçu${n > 1 ? "s" : ""} sur 24 h`;
  return box.to_sort > 0
    ? `Active — ${received}, ${box.to_sort} à classer chez les clients`
    : `Active — ${received}`;
}

/** The assistant's voice in one line (ADR-071). */
export function voiceSummary(voice: AdminVoice): string {
  if (!voice.tried_at) return "À essayer avant de l'activer";
  return voice.enabled
    ? "Activée : le micro est dans la fenêtre de l'assistant"
    : "Essayée, coupée : l'assistant répond à l'écrit";
}

/** The conversation in real time in one line (ADR-073). */
export function liveSummary(live: AdminLive): string {
  if (live.key_source === "none")
    return "Coupée — clé ElevenLabs à enregistrer";
  if (!live.tried_at) return "À essayer avant de l'activer";
  return live.enabled
    ? "Activée : on parle à Pilao en temps réel"
    : "Essayée, coupée : le micro répond tour après tour";
}

/** LiveKit, the second choice, in one line (ADR-094): who answers the next conversation. */
export function livekitSummary({ enabled, livekit }: AdminLive): string {
  if (!livekit.url) return "Pas encore réglé : ElevenLabs s'occupe de tout";
  if (!livekit.tried_at) return "À essayer avant de le choisir";
  if (!livekit.enabled) return "Essayé, pas choisi : ElevenLabs répond";
  if (!enabled)
    return "Choisi, mais la conversation en temps réel est coupée ci-dessus";
  return livekit.service
    ? "Choisi : les conversations passent par LiveKit"
    : "Choisi, mais le service de voix est arrêté : ElevenLabs répond";
}

const SAID: Record<string, string> = {
  male: "homme",
  female: "femme",
  neutral: "voix neutre",
  young: "jeune",
  middle_aged: "adulte",
  "middle-aged": "adulte",
  old: "âgée",
};

/** « femme, adulte, accent parisian »: what tells two voices apart before one listens. */
export function voiceDetail(
  voice: Pick<AdminLiveVoice, "gender" | "age" | "accent">,
): string {
  return [
    SAID[voice.gender] ?? voice.gender,
    SAID[voice.age] ?? voice.age,
    voice.accent && `accent ${voice.accent}`,
  ]
    .filter(Boolean)
    .join(", ");
}

/** The last conversation somebody opened: whether the voice did speak. */
export function lastLive(last: AdminLiveLast): string {
  const at = formatDateTimeShort(last.at);
  return last.ok
    ? `Dernière conversation en temps réel ouverte le ${at}.`
    : `Le ${at}, la conversation ne s'est pas ouverte : l'autre voix a répondu. Raison : ${last.problem ?? "inconnue"}.`;
}

export function robotSummary(robot: AdminDceRobot): string {
  if (!robot.enabled) return "Coupé — mode guidé pour tous les clients";
  return `Activé — ${robot.succeeded_24h} réussies, ${robot.failed_24h} en échec sur 24 h`;
}
