/** The platform administration (super admin): its screens and where a sign-in may go back. */

import type { IconName } from "@/components/icon";
import { ROLES, label } from "@/lib/labels";
import type { AdminOrgUser } from "@/lib/types";

export const ADMIN_NAV: { href: string; label: string; icon: IconName }[] = [
  { href: "/admin", label: "Vue d'ensemble", icon: "dashboard" },
  { href: "/admin/entreprises", label: "Entreprises", icon: "profile" },
  { href: "/admin/couts-ia", label: "Coûts de l'IA", icon: "results" },
  { href: "/admin/technique", label: "Technique", icon: "todo" },
  { href: "/admin/plateformes", label: "Plateformes des DCE", icon: "bids" },
  { href: "/admin/dce", label: "Tous les DCE", icon: "tenders" },
  { href: "/admin/demandes", label: "Demandes de clients", icon: "requests" },
  { href: "/admin/avis", label: "Avis des testeurs", icon: "documents" },
  { href: "/admin/journal", label: "Journal", icon: "vault" },
  { href: "/admin/modules", label: "Modules", icon: "start" },
  { href: "/admin/formules", label: "Formules", icon: "bids" },
  { href: "/admin/reglages", label: "Réglages", icon: "settings" },
];

const ACCESS_PAGES = ["/admin/connexion", "/admin/activation"];

/** After sign-in: only a screen of the administration, never another site or the way in. */
export function safeAdminNext(value: string | null): string {
  if (!value || value.startsWith("//")) return "/admin";
  const path = value.split(/[?#]/)[0];
  const inside = path === "/admin" || path.startsWith("/admin/");
  return inside && !ACCESS_PAGES.includes(path) ? value : "/admin";
}

/** The sign-in page, coming back to ``pathname`` + ``search`` afterwards. */
export function adminSignInPath(pathname: string, search: string): string {
  return `/admin/connexion?suite=${encodeURIComponent(pathname + search)}`;
}

/** "2026-11" → "novembre 2026". */
export function monthLabel(month: string): string {
  const [year, index] = month.split("-").map(Number);
  return new Intl.DateTimeFormat("fr-FR", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(year, index - 1, 1)));
}

/** The platform journal's actions (``platform_audit_logs.action``), in French. */
export const AUDIT_LABELS: Record<string, string> = {
  access_reset: "Accès créé ou réinitialisé (serveur)",
  disabled: "Accès fermé (serveur)",
  setup_completed: "Accès activé",
  login: "Connexion",
  login_failed: "Connexion refusée",
  logout: "Déconnexion",
  recovery_code_used: "Code de secours utilisé",
  organization_viewed: "Fiche consultée",
  organization_created: "Entreprise créée",
  organization_suspended: "Entreprise suspendue",
  organization_reactivated: "Entreprise réactivée",
  organization_deleted: "Entreprise supprimée",
  deletion_cancelled: "Suppression annulée",
  user_invited: "Utilisateur invité",
  invitation_resent: "Invitation renvoyée",
  verification_resent: "E-mail de confirmation renvoyé",
  password_reset_sent: "Lien de mot de passe envoyé",
  role_changed: "Rôle changé",
  user_logged_out: "Utilisateur déconnecté partout",
  user_removed: "Utilisateur retiré",
  step_up_failed: "Code refusé",
  module_enabled: "Module activé",
  module_disabled: "Module désactivé",
  request_stopped: "Demande d'un client arrêtée",
  plan_created: "Formule créée",
  plan_updated: "Formule modifiée",
  plan_archived: "Formule archivée",
  plan_unarchived: "Formule désarchivée",
  plan_default_set: "Formule par défaut changée",
  plan_changed: "Formule de l'entreprise changée",
  credits_added: "Crédits ajoutés",
  credit_price_changed: "Prix d'une action changé",
  setting_changed: "Réglage changé",
  setting_reset: "Réglage remis à la valeur du serveur",
  api_key_replaced: "Clé OpenRouter remplacée",
  api_key_reset: "Clé OpenRouter remise à celle du serveur",
  voice_tried: "Voix de l'assistant essayée",
  live_tried: "Conversation en temps réel essayée",
  live_key_replaced: "Clé ElevenLabs enregistrée",
  live_key_removed: "Clé ElevenLabs retirée",
  livekit_set: "Projet LiveKit enregistré",
  livekit_tried: "LiveKit essayé",
  livekit_removed: "Projet LiveKit retiré",
  import_started: "Import lancé à la main",
  dce_library_deposited: "DCE d'une annonce déposé",
  dce_library_completed: "Fichier ajouté au DCE d'une annonce",
  dce_library_file_removed: "Fichier supprimé du DCE d'une annonce",
  dce_library_skipped: "Annonce passée (Tous les DCE)",
  dce_library_reset: "Annonce remise dans la liste (Tous les DCE)",
  dce_library_collected: "Robot des DCE lancé à la main",
  dce_library_cleared: "DCE déjà téléchargés effacés du serveur",
  dce_desk_key_created: "Clé du programme des DCE créée",
  dce_desk_key_closed: "Clé du programme des DCE fermée",
};

export function auditLabel(action: string): string {
  return AUDIT_LABELS[action] ?? action;
}

/** A module's short name, for the pills of the companies list (lot 3). */
const MODULE_SHORT: Record<string, string> = {
  veille: "Veille",
  reponse: "Réponse",
  assistant: "Assistant",
};

export function moduleShort(key: string): string {
  return MODULE_SHORT[key] ?? key;
}

export type UserAction =
  | "invitation"
  | "verification"
  | "password-reset"
  | "role"
  | "logout"
  | "remove";

/** What the administration may do for a company's user (spec §2.4). Nothing is e-mailed
 * for a suspended company. */
export function userActions(u: AdminOrgUser, suspended: boolean): UserAction[] {
  const sends: UserAction[] =
    u.status === "invited" || u.status === "invitation_expired"
      ? ["invitation"]
      : u.status === "unverified"
        ? ["verification", "password-reset"]
        : ["password-reset"];
  return [
    ...(suspended ? [] : sends),
    "role",
    ...(u.has_sessions ? (["logout"] as const) : []),
    "remove",
  ];
}

/** One line's details in the journal: who was concerned, a reason, a mode. Never content. */
export function auditDetail(meta: Record<string, unknown>): string {
  const parts: string[] = [];
  const text = (key: string) =>
    typeof meta[key] === "string" ? (meta[key] as string) : null;
  const who = text("email") ?? text("name");
  if (who) parts.push(who);
  if (text("role"))
    parts.push(`rôle : ${label(ROLES, text("role") as string)}`);
  if (text("setting") && text("label"))
    parts.push(`${text("label")} : ${shown(meta.from)} → ${shown(meta.to)}`); // lot 5
  else if (typeof meta.from === "number" && typeof meta.to === "number")
    parts.push(`${meta.from} → ${meta.to} crédits`); // an action's price
  else if (text("from") && text("to"))
    parts.push(`${text("from")} → ${text("to")}`); // a company's plan
  if (typeof meta.amount === "number")
    parts.push(`${meta.amount} crédit${meta.amount > 1 ? "s" : ""}`);
  if (typeof meta.organizations === "number")
    parts.push(
      `${meta.organizations} entreprise${meta.organizations > 1 ? "s" : ""}`,
    );
  if (text("reason")) parts.push(`Raison : ${text("reason")}`);
  if (meta.mode === "immediate") parts.push("effacée tout de suite");
  if (meta.mode === "scheduled") parts.push("effacement dans 30 jours");
  if (typeof meta.left === "number")
    parts.push(`${meta.left} codes de secours restants`);
  if (text("last4")) parts.push(`clé •••• ${text("last4")}`); // never the key itself
  if (text("notice")) parts.push(text("notice") as string); // « Tous les DCE »
  if (text("filename")) parts.push(text("filename") as string);
  if (typeof meta.files === "number")
    parts.push(`${meta.files} fichier${meta.files > 1 ? "s" : ""}`);
  if (text("source")) parts.push((text("source") as string).toUpperCase()); // an import
  return parts.join(" · ") || "—";
}

/** A setting's value in the journal (lot 5). */
function shown(value: unknown): string {
  if (value === true) return "actif";
  if (value === false) return "coupé";
  if (value === "" || value === null || value === undefined) return "aucune";
  return String(value);
}
