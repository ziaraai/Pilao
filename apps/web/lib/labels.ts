export const DCE_KINDS: Record<string, string> = {
  rc: "Règlement de la consultation",
  ccap: "CCAP",
  cctp: "CCTP",
  ae: "Acte d'engagement",
  bpu: "BPU",
  dpgf: "DPGF",
  dqe: "DQE",
  annex: "Annexe",
  other: "Autre",
};

export const VAULT_KINDS: Record<string, string> = {
  kbis: "Extrait Kbis",
  rne_certificate: "Attestation RNE",
  urssaf_vigilance: "Attestation de vigilance URSSAF",
  tax_compliance: "Attestation de régularité fiscale",
  cibtp_certificate: "Certificat CIBTP",
  insurance_rc_pro: "Assurance RC professionnelle",
  insurance_decennale: "Assurance décennale",
  qualification: "Qualification / certification",
  person_certificate: "Attestation d'une personne (SST, CACES…)",
  other: "Autre document",
};

export const VAULT_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending_review: { label: "À confirmer", tone: "info" },
  valid: { label: "Valide", tone: "ok" },
  expiring: { label: "Expire bientôt", tone: "warning" },
  expired: { label: "Expiré", tone: "danger" },
  mismatch: { label: "SIREN différent", tone: "danger" },
};

export const BID_STATUS: Record<string, string> = {
  to_review: "À étudier",
  in_progress: "En cours",
  submitted: "Déposé",
  won: "Gagné",
  lost: "Perdu",
  dropped: "Abandonné",
};

export const JOB_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "En attente", tone: "info" },
  processing: { label: "En cours", tone: "info" },
  reading: { label: "Lecture en cours", tone: "info" },
  ready: { label: "Prêt", tone: "ok" },
  done: { label: "Lu", tone: "ok" },
  error: { label: "Erreur", tone: "danger" },
};

export const SECTION_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "En attente", tone: "neutral" },
  generating: { label: "Rédaction en cours", tone: "info" },
  ready: { label: "Rédigé", tone: "ok" },
  error: { label: "Erreur", tone: "danger" },
};

export const FLAG_LABEL: Record<string, string> = {
  to_complete: "À compléter",
  commitment: "Engagement à valider",
  number: "Chiffre à vérifier",
  name: "Nom à vérifier",
  length: "Longueur",
};

export const CONFORMITY_STATUS: Record<string, { label: string; tone: Tone }> =
  {
    missing: { label: "Absente", tone: "danger" },
    partial: { label: "Partielle", tone: "warning" },
    covered: { label: "Couverte", tone: "ok" },
  };

export const DOC_CHECK: Record<string, { label: string; tone: Tone }> = {
  available: { label: "Disponible", tone: "ok" },
  expires_before_deadline: {
    label: "Expire avant la date limite",
    tone: "warning",
  },
  expired: { label: "Expiré", tone: "danger" },
  unconfirmed: { label: "À confirmer", tone: "info" },
  mismatch: { label: "SIREN différent", tone: "danger" },
  missing: { label: "Manquant", tone: "danger" },
  to_prepare: { label: "À préparer", tone: "neutral" },
};

export const VERDICT: Record<string, { label: string; tone: Tone }> = {
  go: { label: "Favorable", tone: "ok" },
  to_study: { label: "À étudier", tone: "warning" },
  no_go: { label: "Défavorable", tone: "danger" },
};

export const FACTOR_TONE: Record<string, Tone> = {
  ok: "ok",
  warning: "warning",
  blocking: "danger",
  unknown: "neutral",
};

export const REQUIREMENT_CATEGORY: Record<string, string> = {
  frequency: "Fréquence",
  surface: "Surfaces",
  product: "Produits",
  schedule: "Horaires",
  staff: "Personnel",
  equipment: "Matériel",
  quality: "Qualité",
  safety: "Sécurité",
  environment: "Environnement",
  reporting: "Suivi / reporting",
  other: "Autre",
};

export const IMPORTANCE: Record<string, string> = {
  mandatory: "Obligatoire",
  expected: "Attendu",
  nice_to_have: "Souhaitable",
};

export type Tone = "ok" | "warning" | "danger" | "info" | "neutral";

export function label(
  map: Record<string, string>,
  key: string | null | undefined,
): string {
  return key ? (map[key] ?? key) : "—";
}

export const ROLES: Record<string, string> = {
  org_admin: "Administrateur",
  org_member: "Collaborateur",
};

export const MEMBER_STATUS: Record<string, { label: string; tone: Tone }> = {
  active: { label: "Actif", tone: "ok" },
  invited: { label: "Invitation envoyée", tone: "info" },
  invitation_expired: { label: "Invitation expirée", tone: "warning" },
};

/** An agent's contract (ADR-099): counted by trade in the profile, « 8 CDI, 2 CDD ». */
export const CONTRACT_TYPES: Record<string, string> = {
  cdi: "CDI",
  cdd: "CDD",
  temp: "Intérimaire",
  apprentice: "Apprenti(e)",
};

/** « SST (Ana Silva) » for the certificate of a person, else the kind of the paper. */
export function vaultTitle(doc: {
  kind: string;
  person_name?: string | null;
  training?: string | null;
}): string {
  return doc.training && doc.person_name
    ? `${doc.training} (${doc.person_name})`
    : (VAULT_KINDS[doc.kind] ?? doc.kind);
}
