"use client";

import { type FormEvent, useState } from "react";

import { Alert, Button, Field, Input, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import {
  durationText,
  hourText,
  parisToday,
  parseDuration,
} from "@/lib/crm-execution";
import { useAction } from "@/lib/hooks";
import type { CrmAgent, CrmVisit } from "@/lib/types";

/** The agents to put on a visit or a slot, as check boxes. */
export function AgentChoice({
  id,
  agents,
  value,
  onChange,
}: {
  id: string;
  agents: CrmAgent[];
  value: string[];
  onChange: (ids: string[]) => void;
}) {
  if (agents.length === 0)
    return (
      <p className="text-sm text-slate-600">
        Aucun agent : ajoutez-les dans Équipe.
      </p>
    );
  return (
    <fieldset className="flex flex-wrap gap-x-4 gap-y-2">
      <legend className="sr-only">Agents</legend>
      {agents.map((a) => (
        <label
          key={a.id}
          htmlFor={`${id}-${a.id}`}
          className="flex items-center gap-2 text-sm text-slate-800"
        >
          <input
            id={`${id}-${a.id}`}
            type="checkbox"
            className="h-4 w-4 rounded border-slate-400"
            checked={value.includes(a.id)}
            onChange={(e) =>
              onChange(
                e.target.checked
                  ? [...value, a.id]
                  : value.filter((x) => x !== a.id),
              )
            }
          />
          {a.name}
        </label>
      ))}
    </fieldset>
  );
}

/** Add a visit (POST to `path`) or move one (PUT `/crm/visits/{id}`): day, hour, length,
 * agents, a note for the agents. */
export function VisitForm({
  path,
  visit,
  agents,
  onSaved,
  onCancel,
}: {
  path?: string;
  visit?: CrmVisit;
  agents: CrmAgent[];
  onSaved: (visit: CrmVisit) => void;
  onCancel: () => void;
}) {
  const [day, setDay] = useState(visit?.day ?? parisToday());
  const [start, setStart] = useState(
    visit ? hourText(visit.start_time) : "08:00",
  );
  const [length, setLength] = useState(
    durationText(visit?.duration_minutes ?? 120),
  );
  const [agentIds, setAgentIds] = useState<string[]>(
    visit?.agents.map((a) => a.agent_id) ?? [],
  );
  const [note, setNote] = useState(visit?.office_note ?? "");
  const save = useAction();
  const id = visit ? `visit-${visit.id}` : "visit-new";

  async function submit(e: FormEvent) {
    e.preventDefault();
    const minutes = parseDuration(length);
    if (minutes === null || minutes < 15 || minutes > 1440) {
      save.setError(
        "Durée : entre 15 min et 24 h, par exemple « 2 h » ou « 1h30 ».",
      );
      return;
    }
    const json = {
      day,
      start_time: start,
      duration_minutes: minutes,
      agent_ids: agentIds,
      office_note: note || null,
    };
    const res = await save.run(() =>
      visit
        ? api<CrmVisit>(`/crm/visits/${visit.id}`, { method: "PUT", json })
        : api<CrmVisit>(path ?? "", { json }),
    );
    if (res) onSaved(res);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Jour" htmlFor={`${id}-day`}>
          <Input
            id={`${id}-day`}
            type="date"
            value={day}
            onChange={(e) => setDay(e.target.value)}
            required
          />
        </Field>
        <Field label="Heure" htmlFor={`${id}-start`}>
          <Input
            id={`${id}-start`}
            type="time"
            value={start}
            onChange={(e) => setStart(e.target.value)}
            required
          />
        </Field>
        <Field
          label="Durée"
          htmlFor={`${id}-length`}
          hint="« 2 h », « 1h30 », « 45 min »"
        >
          <Input
            id={`${id}-length`}
            value={length}
            onChange={(e) => setLength(e.target.value)}
            required
          />
        </Field>
      </div>
      <div className="space-y-1">
        <p className="text-sm font-medium text-slate-800">Agents</p>
        <AgentChoice
          id={`${id}-agents`}
          agents={agents}
          value={agentIds}
          onChange={setAgentIds}
        />
      </div>
      <Field
        label="Consigne pour les agents"
        htmlFor={`${id}-note`}
        hint="Visible sur leur page : code d'accès, clés, produit à prévoir…"
      >
        <Textarea
          id={`${id}-note`}
          rows={2}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          maxLength={2000}
        />
      </Field>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" busy={save.busy}>
          Enregistrer
        </Button>
        <Button variant="ghost" type="button" onClick={onCancel}>
          Annuler
        </Button>
      </div>
    </form>
  );
}
