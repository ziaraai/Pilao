"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { ProjectForm } from "@/components/crm/project-form";
import { Card, PageTitle } from "@/components/ui";

function NewProject() {
  const router = useRouter();
  const client = useSearchParams().get("client") ?? "";
  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <PageTitle
        title="Nouveau chantier"
        intro="Un travail ponctuel : pour qui, où, quoi. Les dates se placent ensuite."
        icon="projects"
        color="green"
      />
      <Card title="Le chantier" color="green">
        <ProjectForm
          clientId={client}
          onSaved={(p) => router.replace(`/crm/chantiers/${p.id}`)}
          onCancel={() => router.push("/crm/chantiers")}
        />
      </Card>
    </div>
  );
}

export default function NewProjectPage() {
  return (
    <Suspense>
      <NewProject />
    </Suspense>
  );
}
