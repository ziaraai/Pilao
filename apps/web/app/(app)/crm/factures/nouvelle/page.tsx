"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { InvoiceEditor } from "@/components/crm/invoice-editor";
import { Card, PageTitle } from "@/components/ui";

function NewInvoice() {
  const router = useRouter();
  const client = useSearchParams().get("client") ?? "";
  return (
    <div className="space-y-6">
      <PageTitle
        title="Nouvelle facture"
        subtitle="Une facture libre : elle reste un brouillon tant que vous ne l'émettez pas."
        icon="invoice"
        color="green"
      />
      <Card title="La facture" color="green">
        <InvoiceEditor
          clientId={client}
          onSaved={(i) => router.replace(`/crm/factures/${i.id}`)}
        />
      </Card>
    </div>
  );
}

export default function NewInvoicePage() {
  return (
    <Suspense>
      <NewInvoice />
    </Suspense>
  );
}
