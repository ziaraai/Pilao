"use client";

import { useState } from "react";

import { Alert, Button, Card, Field, Input, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { UsualPromise } from "@/lib/types";

/** The promises most buyers ask (ADR-099): the company writes what it accepts to keep, once.
 * Pilao never proposes a value: the example stays in grey. */
export function UsualCommitments({ onChange }: { onChange: () => void }) {
  const list = useApi<UsualPromise[]>("/profile/commitments");
  if (list.error) return <Alert tone="danger">{list.error}</Alert>;
  if (!list.data) return <Loading />;
  return (
    <CommitmentsForm
      list={list.data}
      onSaved={(l) => {
        list.setData(l);
        onChange();
      }}
    />
  );
}

function CommitmentsForm({
  list,
  onSaved,
}: {
  list: UsualPromise[];
  onSaved: (list: UsualPromise[]) => void;
}) {
  const [draft, setDraft] = useState<Record<string, string>>(() =>
    Object.fromEntries(list.map((c) => [c.key, c.value ?? ""])),
  );
  const [saved, setSaved] = useState(false);
  const save = useAction();

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const changed = list.filter((c) => draft[c.key].trim() !== (c.value ?? ""));
    const ok = await save.run(async () => {
      let last = list;
      for (const c of changed)
        last = await api<UsualPromise[]>(`/profile/commitments/${c.key}`, {
          method: "PUT",
          json: { value: draft[c.key].trim() || null },
        });
      return last;
    });
    if (!ok) return;
    setSaved(true);
    onSaved(ok);
  }

  return (
    <Card title="Vos engagements habituels" color="brand">
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <p className="text-sm text-slate-700">
          Ce que vous tenez sur tous vos marchés. Pilao les écrit dans vos
          mémoires, tels quels. Laissez vide ce que vous ne promettez pas.
        </p>
        <div className="grid items-end gap-3 @2xl/page:grid-cols-2">
          {list.map((c) => (
            <Field key={c.key} label={c.label} htmlFor={`promise-${c.key}`}>
              <Input
                id={`promise-${c.key}`}
                placeholder={`ex. ${c.example}`}
                maxLength={300}
                value={draft[c.key]}
                onChange={(e) => {
                  setSaved(false);
                  setDraft((d) => ({ ...d, [c.key]: e.target.value }));
                }}
              />
            </Field>
          ))}
        </div>
        {save.error && <Alert tone="danger">{save.error}</Alert>}
        {saved && <Alert tone="ok">Engagements enregistrés.</Alert>}
        <Button type="submit" busy={save.busy}>
          Enregistrer
        </Button>
      </form>
    </Card>
  );
}
