"use client";

import { type FormEvent, useState } from "react";

import { Alert, Button, Field, Input, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { CrmClient, CrmClientItem, CrmProject } from "@/lib/types";

/** A one-off work: the client and its address, what is done, notes. */
export function ProjectForm({
  project,
  clientId = "",
  onSaved,
  onCancel,
}: {
  project?: CrmProject;
  clientId?: string;
  onSaved: (project: CrmProject) => void;
  onCancel?: () => void;
}) {
  const [client, setClient] = useState(project?.client_id ?? clientId);
  const [site, setSite] = useState(project?.site_id ?? "");
  const [title, setTitle] = useState(project?.title ?? "");
  const [notes, setNotes] = useState(project?.notes ?? "");
  const save = useAction();
  const clients = useApi<CrmClientItem[]>("/crm/clients");
  const chosen = useApi<CrmClient>(client ? `/crm/clients/${client}` : null);
  const sites = chosen.data?.id === client ? chosen.data.sites : [];
  const options = [...(clients.data ?? [])];
  if (project && !options.some((c) => c.id === project.client_id))
    options.push({
      id: project.client_id,
      name: project.client_name,
    } as CrmClientItem);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!client) {
      save.setError("Choisissez le client.");
      return;
    }
    const json = {
      client_id: client,
      site_id: site || null,
      title,
      notes: notes || null,
    };
    const res = await save.run(() =>
      project
        ? api<CrmProject>(`/crm/projects/${project.id}`, {
            method: "PUT",
            json,
          })
        : api<CrmProject>("/crm/projects", { json }),
    );
    if (res) onSaved(res);
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <div className="grid gap-4 @2xl/page:grid-cols-2">
        <Field label="Client" htmlFor="project-client">
          <Select
            id="project-client"
            value={client}
            onChange={(e) => {
              setClient(e.target.value);
              setSite("");
            }}
          >
            <option value="">Choisir le client…</option>
            {options.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Adresse d'intervention" htmlFor="project-site">
          <Select
            id="project-site"
            value={site}
            disabled={sites.length === 0}
            onChange={(e) => setSite(e.target.value)}
          >
            <option value="">Celle du client</option>
            {sites.map((s) => (
              <option key={s.id} value={s.id}>
                {[s.name, s.city].filter(Boolean).join(" — ")}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Field label="Objet du chantier" htmlFor="project-title">
        <Input
          id="project-title"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          required
          maxLength={300}
          placeholder="Remise en état après travaux, vitrerie, décapage…"
        />
      </Field>
      <Field
        label="Notes"
        htmlFor="project-notes"
        hint="Pour le bureau : accès, matériel, contact sur place."
      >
        <Textarea
          id="project-notes"
          rows={3}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          maxLength={4000}
        />
      </Field>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" busy={save.busy}>
          Enregistrer
        </Button>
        {onCancel && (
          <Button variant="ghost" type="button" onClick={onCancel}>
            Annuler
          </Button>
        )}
      </div>
    </form>
  );
}
