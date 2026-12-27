/** The fields of the profile's lists: the profile page and the « Ce qu'il manque » window. */
import { formatDate } from "@/lib/format";
import type { ProfileColumn } from "@/lib/profile-lists";

const count = new Intl.NumberFormat("fr-FR");
const years = (v: string | number) => `${v} an${Number(v) > 1 ? "s" : ""}`;

export const PERSON_COLUMNS: ProfileColumn[] = [
  {
    key: "name",
    label: "Prénom et nom",
    required: true,
    placeholder: "ex. Ana Silva",
  },
  {
    key: "role",
    label: "Rôle",
    type: "choice",
    required: true,
    choices: {
      site_manager: "Responsable de chantier",
      deputy: "Suppléant",
      team_leader: "Chef d'équipe",
      other: "Autre",
    },
  },
  {
    key: "job_title",
    label: "Poste",
    placeholder: "ex. Responsable d'exploitation",
  },
  {
    key: "years_total",
    label: "Années d'expérience",
    type: "number",
    placeholder: "ex. 12",
    tell: (v) => `${years(v)} d'expérience`,
  },
  {
    key: "years_company",
    label: "Dont dans votre entreprise",
    type: "number",
    placeholder: "ex. 5",
    tell: (v) => `${years(v)} dans l'entreprise`,
  },
  {
    key: "diplomas",
    label: "Diplômes et formations",
    placeholder: "ex. CQP chef d'équipe, SST",
  },
  {
    key: "worksites",
    label: "Trois chantiers suivis",
    type: "area",
    placeholder: "ex. Écoles de Lyon 3e, depuis 2021",
    tell: false,
  },
  {
    key: "cv_file_id",
    label: "CV",
    type: "file",
    hint: "Sans adresse ni date de naissance : un acheteur n'en a pas besoin.",
  },
  {
    key: "agreed",
    label:
      "Cette personne accepte que son nom et son CV soient donnés aux acheteurs",
    type: "check",
  },
];

export const HUMAN_RESOURCE_COLUMNS: ProfileColumn[] = [
  {
    key: "qualification",
    label: "Qualification",
    required: true,
    placeholder: "ex. Agent de propreté",
  },
  {
    key: "count",
    label: "Nombre",
    type: "number",
    required: true,
    placeholder: "ex. 4",
    tell: (v) => `× ${v}`,
  },
  {
    key: "status",
    label: "Contrats",
    placeholder: "ex. 8 CDI, 2 CDD",
  },
  {
    key: "description",
    label: "Précisions",
    placeholder: "ex. CQP, temps partiel",
    hint: "diplômes, habilitations, temps de travail, ancienneté : Pilao les reprend dans le mémoire.",
  },
];

export const EQUIPMENT_COLUMNS: ProfileColumn[] = [
  {
    key: "name",
    label: "Matériel",
    required: true,
    placeholder: "ex. Autolaveuse Nilfisk SC351",
  },
  {
    key: "quantity",
    label: "Quantité",
    type: "number",
    placeholder: "ex. 2",
    tell: (v) => `× ${v}`,
  },
  {
    key: "category",
    label: "Type de matériel",
    placeholder: "ex. autolaveuse, monobrosse",
    hint: "sert à regrouper votre matériel par type dans la liste des moyens matériels du dossier.",
  },
  { key: "brand", label: "Marque", placeholder: "ex. Nilfisk" },
  { key: "model", label: "Modèle", placeholder: "ex. SC351" },
  {
    key: "noise_db",
    label: "Bruit en dB(A)",
    type: "number",
    placeholder: "ex. 68",
    tell: (v) => `${v} dB(A)`,
  },
  {
    key: "last_check_on",
    label: "Dernière vérification",
    type: "date",
    tell: (v) => `vérifié le ${formatDate(String(v))}`,
  },
  {
    key: "ownership",
    label: "Propriété",
    type: "choice",
    choices: { owned: "à l'entreprise", rented: "en location" },
  },
];

export const PRODUCT_COLUMNS: ProfileColumn[] = [
  {
    key: "name",
    label: "Produit",
    required: true,
    placeholder: "ex. Détergent neutre pour sols",
  },
  { key: "brand", label: "Marque", placeholder: "ex. Tork" },
  { key: "model", label: "Référence", placeholder: "ex. 420103" },
  { key: "usage", label: "Usage", placeholder: "ex. sols et surfaces" },
  {
    key: "standard",
    label: "Norme ou écolabel",
    placeholder: "ex. Ecolabel européen",
  },
  { key: "sheet_file_id", label: "Fiche de sécurité", type: "file" },
  {
    key: "sheet_date",
    label: "Date de la fiche",
    type: "date",
    tell: (v) => `fiche du ${formatDate(String(v))}`,
  },
];

export const CERTIFICATION_COLUMNS: ProfileColumn[] = [
  {
    key: "name",
    label: "Certification",
    required: true,
    placeholder: "ex. Qualipropre",
  },
  {
    key: "number",
    label: "Numéro",
    placeholder: "ex. QP-2024-0123",
    tell: (v) => `n° ${v}`,
  },
  {
    key: "valid_until",
    label: "Valable jusqu'au",
    type: "date",
    tell: (v) => `jusqu'au ${formatDate(String(v))}`,
  },
];

export const REFERENCE_COLUMNS: ProfileColumn[] = [
  {
    key: "client_name",
    label: "Client",
    required: true,
    placeholder: "ex. Ville de Montbrison",
  },
  {
    key: "client_type",
    label: "Type de client",
    type: "choice",
    required: true,
    choices: { public: "Public", private: "Privé" },
    tell: (v) => (v === "public" ? "client public" : "client privé"),
  },
  {
    key: "title",
    label: "Objet du marché",
    required: true,
    placeholder: "ex. Nettoyage des écoles et du gymnase",
    tell: false,
  },
  { key: "location", label: "Lieu", placeholder: "ex. Montbrison" },
  { key: "department", label: "Département", placeholder: "ex. 42" },
  { key: "year", label: "Année", type: "number", placeholder: "ex. 2024" },
  {
    key: "amount_cents",
    label: "Montant (€ HT)",
    type: "euros",
    placeholder: "ex. 85 000",
    prices: true,
  },
  {
    key: "surface_m2",
    label: "Surface (m²)",
    type: "number",
    placeholder: "ex. 4200",
    tell: (v) => `${count.format(Number(v))} m²`,
  },
  { key: "sector", label: "Secteur", placeholder: "ex. Scolaire, bureaux" },
  {
    key: "contact",
    label: "Contact chez le client",
    placeholder: "ex. Mme Roy, 04 77 00 00 00",
    tell: (v) => `contact : ${v}`,
  },
  {
    key: "citation",
    label: "Le client accepte d'être cité",
    type: "choice",
    choices: { yes: "Oui", no: "Non, ne jamais le citer" },
    hint: "sans son accord, son contact n'est pas donné ; « non » retire ce chantier de vos dossiers.",
    tell: false,
  },
];

/** A promise or another piece of information: a subject, and what the company says of it. */
export const FACT_COLUMNS: ProfileColumn[] = [
  {
    key: "label",
    label: "Sujet",
    required: true,
    placeholder: "ex. Contrôle qualité",
  },
  {
    key: "value",
    label: "Ce que vous en dites",
    type: "area",
    required: true,
    placeholder: "ex. Un contrôle par mois avec le client",
  },
];
