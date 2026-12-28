"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { QuoteEditor } from "@/components/crm/quote-editor";
import { Card, PageTitle } from "@/components/ui";

function NewQuote() {
  const router = useRouter();
  const client = useSearchParams().get("client") ?? "";
  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <PageTitle
        title="Nouveau devis"
        intro="Un devis forfaitaire pour un client : le Word et le PDF se préparent à l'enregistrement."
        icon="quotes"
        color="green"
      />
      <p className="text-sm text-slate-700">
        Ce devis existe déjà en Excel, en PDF ou sur papier ?{" "}
        <Link
          href="/crm/devis/importer"
          className="font-semibold text-brand-navy underline"
        >
          Importer un devis
        </Link>
      </p>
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
