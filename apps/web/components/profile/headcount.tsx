"use client";

import { useState } from "react";

import { useQuestion } from "@/components/dialog";
import { Alert, Button, Card, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { mergeText, typedHeadcount } from "@/lib/headcount";
import { useAction, useApi } from "@/lib/hooks";
import type { Headcount, TeamLine } from "@/lib/types";

/** How many people the company employs, given once (ADR-107): the lines of the team may count
 * someone twice, so Pilao says it and never chooses the figure by itself. */
export function HeadcountCard({
  version,
  onMerged,
}: {
  /** Changes when the lines do: read again. */
  version: string;
  onMerged: () => void;
}) {
  const state = useApi<Headcount>(`/profile/headcount?v=${version}`);
  if (state.error) return <Alert tone="danger">{state.error}</Alert>;
  if (!state.data) return null;
  return (
    <HeadcountForm
      data={state.data}
      onChange={state.setData}
      onMerged={onMerged}
    />
  );
}

function HeadcountForm({
  data,
  onChange,
  onMerged,
}: {
  data: Headcount;
  onChange: (data: Headcount) => void;
  onMerged: () => void;
}) {
  // null: nothing typed here, the field follows what is kept (the assistant may write it too)
  const [typed, setTyped] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const save = useAction();
  const settle = useAction();
  const [ask, question] = useQuestion();
  const value = typed ?? data.total?.toString() ?? "";
  const total = typedHeadcount(value);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const next = await save.run(() =>
      api<Headcount>("/profile/headcount", { method: "PUT", json: { total } }),
    );
    if (!next) return;
    onChange(next);
    setTyped(null);
    setSaved(true);
  }

  async function say(group: TeamLine[], answer: "same" | "apart") {
    const next = await settle.run(() =>
      api<Headcount>(`/profile/headcount/${answer}`, {
        method: "POST",
        json: { ids: group.map((l) => l.id) },
      }),
    );
    if (!next) return;
    onChange(next);
    if (answer === "same") onMerged();
  }

  return (
    <Card title="Effectif total" color="brand">
      <div className="space-y-4">
        <form
          onSubmit={onSubmit}
          className="flex flex-wrap items-start gap-x-3 gap-y-2"
          noValidate
        >
          <Field
            label="Nombre de personnes dans l'entreprise"
            htmlFor="headcount-total"
            hint={
              data.official_range
                ? `Chaque personne une seule fois. Registre officiel : ${data.official_range}.`
                : "Chaque personne une seule fois."
            }
          >
            <Input
              id="headcount-total"
              inputMode="numeric"
              placeholder="ex. 14"
              value={value}
              onChange={(e) => {
                setSaved(false);
                setTyped(e.target.value);
              }}
            />
          </Field>
          {/* on the line of the box, not of the hint under it */}
          <Button
            type="submit"
            className="@md/page:mt-6"
            busy={save.busy}
            disabled={total === undefined}
          >
            Enregistrer
          </Button>
        </form>
        {total === undefined && (
          <Alert tone="warning">Écrivez un nombre, ex. 14.</Alert>
        )}
        {save.error && <Alert tone="danger">{save.error}</Alert>}
        {saved && <Alert tone="ok">Effectif enregistré.</Alert>}
        {data.notice && <Alert tone="warning">{data.notice}</Alert>}
        {data.alike.map((group) => (
          <div
            key={group.map((l) => l.id).join()}
            className="space-y-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-slate-800"
          >
            <p className="font-semibold">Ces lignes se ressemblent :</p>
            <ul className="list-disc pl-5">
              {group.map((l) => (
                <li key={l.id}>
                  {l.count} {l.name}
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="secondary"
                busy={settle.busy}
                onClick={() =>
                  ask({
                    title: "Garder une seule ligne ?",
                    text: mergeText(group),
                    confirmLabel: "Garder une seule ligne",
                    onConfirm: () => say(group, "same"),
                  })
                }
              >
                Ce sont les mêmes personnes
              </Button>
              <Button
                variant="ghost"
                busy={settle.busy}
                onClick={() => say(group, "apart")}
              >
                Ce sont d&apos;autres personnes
              </Button>
            </div>
          </div>
        ))}
        {settle.error && <Alert tone="danger">{settle.error}</Alert>}
      </div>
      {question}
    </Card>
  );
}
