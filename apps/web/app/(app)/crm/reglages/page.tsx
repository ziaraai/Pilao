"use client";

import { DocumentSettingsCards } from "@/components/profile/document-settings";
import { PageTitle } from "@/components/ui";

/** The settings of the CRM's documents (ADR-090); the same cards as Profil → Devis et factures. */
export default function CrmSettingsPage() {
  return (
    <>
      <PageTitle
        title="Réglages"
        subtitle="Le modèle, les numéros et les mentions de vos devis et factures."
        icon="settings"
        color="brand"
      />
      <DocumentSettingsCards crm />
    </>
  );
}
