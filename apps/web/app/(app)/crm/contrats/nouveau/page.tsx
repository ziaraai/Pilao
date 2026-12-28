"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { ContractForm } from "@/components/crm/contract-form";
import { Card, PageTitle } from "@/components/ui";

function NewContract() {
  const router = useRouter();
  const client = useSearchParams().get("client") ?? "";
  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <PageTitle
        title="Nouveau contrat"
        intro="Un contrat d'entretien : ce qui est fait, à quelle fréquence, pour quel prix par an."
        icon="contracts"
        color="green"
      />
      <Card title="Le contrat" color="green">
        <ContractForm
          clientId={client}
          onSaved={(c) => router.replace(`/crm/contrats/${c.id}`)}
        />
      </Card>
    </div>
  );
}

export default function NewContractPage() {
  return (
    <Suspense>
      <NewContract />
    </Suspense>
  );
}
