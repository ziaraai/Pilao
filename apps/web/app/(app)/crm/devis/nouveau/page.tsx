"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { QuoteEditor } from "@/components/crm/quote-editor";
import { Card, PageTitle } from "@/components/ui";

function NewQuote() {
  const router = useRouter();
  const client = useSearchParams().get("client") ?? "";
  return (
    <div className="space-y-6">
      <PageTitle
        title="Nouveau devis"
        subtitle="Un devis forfaitaire pour un client : le Word et le PDF se préparent à l'enregistrement."
        icon="quotes"
        color="green"
      />
      <Card title="Le devis" color="green">
        <QuoteEditor
          clientId={client}
          onSaved={(q) => router.replace(`/crm/devis/${q.id}`)}
        />
      </Card>
    </div>
  );
}

export default function NewQuotePage() {
  return (
    <Suspense>
      <NewQuote />
    </Suspense>
  );
}
