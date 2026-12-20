"use client";

import { type FormEvent, useState } from "react";

import { AgentChoice, VisitForm } from "@/components/crm/visit-form";
import { VisitList } from "@/components/crm/visit-list";
import {
  Alert,
  Button,
  Card,
  Field,
  Input,
  Loading,
  Select,
} from "@/components/ui";
import { api } from "@/lib/api";
import {
  WEEKDAY_LABELS,
  addDays,
  durationText,
  hourText,
  parisToday,
  parseDuration,
  scheduleSummary,
} from "@/lib/crm-execution";
import { useAction, useApi } from "@/lib/hooks";
import type {
  ContractStatus,
  CrmAgent,
  CrmSchedule,
  CrmSlot,
  CrmVisit,
  HolidayMode,
} from "@/lib/types";

const MAX_SLOTS = 14;

type Draft = {
  weekday: number;
  start: string;
  length: string;
  agent_ids: string[];
};

/** « Passages »: the rhythm of the contract, its next visits, a visit added by hand. */
export function ScheduleCard({
  contractId,
  status,
  onChanged,
}: {
  contractId: string;
  status: ContractStatus;
  /** Called after the rhythm is saved or a visit is added (the « Suivi » card reloads). */
  onChanged?: () => void;
}) {
  const today = parisToday();
  const schedule = useApi<CrmSchedule>(`/crm/contracts/${contractId}/schedule`);
  const agents = useApi<CrmAgent[]>("/crm/agents");
  const visits = useApi<CrmVisit[]>(
    `/crm/visits?from=${today}&to=${addDays(today, 56)}&contract_id=${contractId}`,
  );
  const [panel, setPanel] = useState<"none" | "rhythm" | "visit">("none");
  const toggle = (p: "rhythm" | "visit") =>
    setPanel((current) => (current === p ? "none" : p));
  const next = (visits.data ?? [])
    .filter((v) => v.status !== "cancelled")
    .slice(0, 10);
  const names = new Map((agents.data ?? []).map((a) => [a.id, a.name]));
  const s = schedule.data;

  return (
    <Card
      title="Passages"
      color="green"
      icon="planning"
      actions={
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            aria-expanded={panel === "rhythm"}
            onClick={() => toggle("rhythm")}
          >
            Modifier le rythme
          </Button>
          <Button
            variant="secondary"
            aria-expanded={panel === "visit"}
            onClick={() => toggle("visit")}
          >
            Ajouter un passage
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        {schedule.error && <Alert tone="danger">{schedule.error}</Alert>}
        {!s ? (
          <Loading />
        ) : (
          <div className="space-y-2 text-sm">
            <p className="font-semibold text-slate-900">
              {scheduleSummary(s.slots, s.every_weeks)}
            </p>
            {s.slots.length > 0 && (
              <>
                <p className="text-slate-700">
                  Environ {durationText(s.planned_minutes_per_month)} de travail
                  par mois ·{" "}
                  {s.holidays === "skip"
                    ? "pas de passage les jours fériés"
                    : "passages maintenus les jours fériés"}
                  .
                </p>
                <ul className="space-y-0.5 text-slate-700">
                  {s.slots.map((slot, i) => (
                    <li key={slot.id ?? i}>
                      {WEEKDAY_LABELS[slot.weekday]} à{" "}
                      {hourText(slot.start_time)} :{" "}
                      {slot.agent_ids.length ? (
                        slot.agent_ids
                          .map((id) => names.get(id) ?? "agent archivé")
                          .join(", ")
                      ) : (
                        <span className="font-semibold text-amber-800">
                          sans agent
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            )}
            {status !== "active" && (
              <Alert tone="warning">
                Le contrat n&apos;est pas actif : aucun passage n&apos;est créé
                tant qu&apos;il est en pause ou arrêté.
              </Alert>
            )}
          </div>
        )}
        {panel === "rhythm" && s && agents.data && (
          <ScheduleEditor
            contractId={contractId}
            schedule={s}
            agents={agents.data}
            onSaved={(saved) => {
              schedule.setData(saved);
              setPanel("none");
              visits.reload();
              onChanged?.();
            }}
            onCancel={() => setPanel("none")}
          />
        )}
        {panel === "visit" && agents.data && (
          <div className="rounded-md bg-slate-50 p-4">
            <VisitForm
              path={`/crm/contracts/${contractId}/visits`}
              agents={agents.data}
              onSaved={() => {
                setPanel("none");
                visits.reload();
                onChanged?.();
              }}
              onCancel={() => setPanel("none")}
            />
          </div>
        )}
        <div>
          <h3 className="mb-1 text-sm font-bold text-slate-900">
            Prochains passages
          </h3>
          {visits.error && <Alert tone="danger">{visits.error}</Alert>}
          {!visits.data ? (
            <Loading />
          ) : (
            <VisitList
              visits={next}
              empty="Aucun passage prévu dans les 8 semaines : réglez le rythme ou ajoutez un passage."
            />
          )}
        </div>
      </div>
    </Card>
  );
}

function toDraft(schedule: CrmSchedule): Draft[] {
  return schedule.slots.map((s) => ({
    weekday: s.weekday,
    start: hourText(s.start_time),
    length: durationText(s.duration_minutes),
    agent_ids: s.agent_ids,
  }));
}

/** The slots of the rhythm: day, hour, length, agents; every N weeks; public holidays. */
function ScheduleEditor({
  contractId,
  schedule,
  agents,
  onSaved,
  onCancel,
}: {
  contractId: string;
  schedule: CrmSchedule;
  agents: CrmAgent[];
  onSaved: (schedule: CrmSchedule) => void;
  onCancel: () => void;
}) {
  const [slots, setSlots] = useState<Draft[]>(() => toDraft(schedule));
  const [everyWeeks, setEveryWeeks] = useState(String(schedule.every_weeks));
  const [holidays, setHolidays] = useState<HolidayMode>(schedule.holidays);
  const save = useAction();

  const change = (i: number, patch: Partial<Draft>) =>
    setSlots((all) => all.map((s, j) => (j === i ? { ...s, ...patch } : s)));

  async function submit(e: FormEvent) {
    e.preventDefault();
    const weeks = Number(everyWeeks);
    if (!Number.isInteger(weeks) || weeks < 1 || weeks > 52) {
      save.setError("« Toutes les N semaines » : un nombre entre 1 et 52.");
      return;
    }
    const out: Omit<CrmSlot, "id">[] = [];
    for (const [i, s] of slots.entries()) {
      const minutes = parseDuration(s.length);
      if (minutes === null || minutes < 15 || minutes > 1440) {
        save.setError(
          `Plage ${i + 1} : une durée entre 15 min et 24 h, par exemple « 2 h ».`,
        );
        return;
      }
      out.push({
        weekday: s.weekday,
        start_time: s.start,
        duration_minutes: minutes,
        agent_ids: s.agent_ids,
      });
    }
    const res = await save.run(() =>
      api<CrmSchedule>(`/crm/contracts/${contractId}/schedule`, {
        method: "PUT",
        json: { every_weeks: weeks, holidays, slots: out },
      }),
    );
    if (res) onSaved(res);
  }

  return (
    <form onSubmit={submit} className="space-y-4 rounded-md bg-slate-50 p-4">
      <p className="text-sm text-slate-700">
        Les passages des 8 semaines à venir sont recréés ; ceux déplacés à la
        main, pointés ou annotés restent tels quels.
      </p>
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <ul className="space-y-3">
        {slots.map((s, i) => (
          <li
            key={i}
            className="space-y-3 rounded-md bg-white p-3 ring-1 ring-slate-200"
          >
            <div className="grid gap-3 sm:grid-cols-[1fr_8rem_8rem_auto] sm:items-end">
              <Field label="Jour" htmlFor={`slot-${i}-day`}>
                <Select
                  id={`slot-${i}-day`}
                  value={s.weekday}
                  onChange={(e) =>
                    change(i, { weekday: Number(e.target.value) })
                  }
                >
                  {WEEKDAY_LABELS.map((label, d) => (
                    <option key={label} value={d}>
                      {label}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Heure" htmlFor={`slot-${i}-start`}>
                <Input
                  id={`slot-${i}-start`}
                  type="time"
                  value={s.start}
                  onChange={(e) => change(i, { start: e.target.value })}
                  required
                />
              </Field>
              <Field label="Durée" htmlFor={`slot-${i}-length`}>
                <Input
                  id={`slot-${i}-length`}
                  value={s.length}
                  onChange={(e) => change(i, { length: e.target.value })}
                  required
                />
              </Field>
              <Button
                variant="ghost"
                type="button"
                onClick={() => setSlots((all) => all.filter((_, j) => j !== i))}
              >
                Retirer
              </Button>
            </div>
            <AgentChoice
              id={`slot-${i}-agents`}
              agents={agents}
              value={s.agent_ids}
              onChange={(ids) => change(i, { agent_ids: ids })}
            />
          </li>
        ))}
      </ul>
      {slots.length < MAX_SLOTS && (
        <Button
          variant="secondary"
          type="button"
          onClick={() =>
            setSlots((all) => [
              ...all,
              {
                weekday: all.length ? (all[all.length - 1].weekday + 1) % 7 : 0,
                start: all.length ? all[all.length - 1].start : "07:00",
                length: all.length ? all[all.length - 1].length : "2 h",
                agent_ids: all.length ? all[all.length - 1].agent_ids : [],
              },
            ])
          }
        >
          Ajouter une plage
        </Button>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field
          label="Toutes les … semaines"
          htmlFor="every-weeks"
          hint="1 : chaque semaine ; 2 : une semaine sur deux."
        >
          <Input
            id="every-weeks"
            type="number"
            min={1}
            max={52}
            value={everyWeeks}
            onChange={(e) => setEveryWeeks(e.target.value)}
          />
        </Field>
        <Field label="Jours fériés" htmlFor="holidays">
          <Select
            id="holidays"
            value={holidays}
            onChange={(e) => setHolidays(e.target.value as HolidayMode)}
          >
            <option value="skip">Pas de passage</option>
            <option value="keep">Passage maintenu</option>
          </Select>
        </Field>
      </div>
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
