"use client";

import { useState } from "react";

import { Disclosure } from "@/components/blocks";
import { Alert, Button, tableRow } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";

/** « Remettre »: what was archived comes back among the others (ADR-102). */
export function RestoreButton({
  path,
  name,
  onRestored,
}: {
  /** The record's address: `/crm/clients/…`. */
  path: string;
  name: string;
  onRestored: () => void;
}) {
  const action = useAction();
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button
        variant="secondary"
        busy={action.busy}
        aria-label={`Remettre ${name}`}
        onClick={async () => {
          const back = await action.run(() =>
            api(`${path}/restore`, { method: "POST" }),
          );
          if (back) onRestored();
        }}
      >
        Remettre
      </Button>
      {action.error && <Alert tone="danger">{action.error}</Alert>}
    </span>
  );
}

/** Under a list, folded: what was archived from it. Nothing archived: nothing shown. */
export function Archives({
  id,
  path,
  title,
  note,
  version,
  onRestored,
}: {
  id: string;
  /** The list's address: `/crm/agents`. */
  path: string;
  title: string;
  /** What to do once put back. */
  note?: string;
  /** Changes when the list above does: read again. */
  version: number;
  onRestored: () => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <ArchivedRows
      key={version}
      {...{ id, path, title, note, onRestored, open }}
      onToggle={() => setOpen((o) => !o)}
    />
  );
}

function ArchivedRows({
  id,
  path,
  title,
  note,
  open,
  onToggle,
  onRestored,
}: {
  id: string;
  path: string;
  title: string;
  note?: string;
  open: boolean;
  onToggle: () => void;
  onRestored: () => void;
}) {
  const list = useApi<{ id: string; name: string }[]>(`${path}?archived=true`);
  if (!list.data?.length) return null;
  return (
    <Disclosure
      id={id}
      title={`${title} (${list.data.length})`}
      summary={note}
      open={open}
      onToggle={onToggle}
    >
      <ul className="-mx-5 -my-4">
        {list.data.map((r) => (
          <li
            key={r.id}
            className={`flex flex-wrap items-center justify-between gap-3 px-5 py-2.5 ${tableRow}`}
          >
            <span className="font-medium text-slate-800">{r.name}</span>
            <RestoreButton
              path={`${path}/${r.id}`}
              name={r.name}
              onRestored={onRestored}
            />
          </li>
        ))}
      </ul>
    </Disclosure>
  );
}
