"use client";

import Link from "next/link";
import { type ReactNode, useState } from "react";

import {
  Alert,
  Button,
  Field,
  Input,
  Select,
  Spinner,
  Textarea,
} from "@/components/ui";
import { useSeesPrices } from "@/components/prices-only";
import { api } from "@/lib/api";
import { uploadFile } from "@/lib/files";
import { useAction } from "@/lib/hooks";
import {
  draftOf,
  emptyDraft,
  fieldsFor,
  type Held,
  payloadOf,
  type ProfileColumn,
  unreadable,
} from "@/lib/profile-lists";
import type { ProfileItem } from "@/lib/types";

/** A file kept with a line (a CV, a safety sheet): sent at once, opened or taken away here. */
export function FileField({
  id,
  label,
  hint,
  value,
  onChange,
}: {
  id: string;
  label: string;
  hint?: string;
  value: string;
  onChange: (fileId: string) => void;
}) {
  const send = useAction();
  return (
    <div className="space-y-1">
      <span className="block text-sm font-medium text-slate-800">{label}</span>
      <div className="flex min-h-9 flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        {value && (
          <>
            <Link
              href={`/fichier/${value}`}
              target="_blank"
              className="font-semibold text-sky-800 underline"
            >
              Voir le fichier
            </Link>
            <button
              type="button"
              className="font-semibold text-slate-700 underline"
              onClick={() => onChange("")}
            >
              Retirer
            </button>
          </>
        )}
        <input
          id={id}
          type="file"
          className="peer sr-only"
          onChange={async (e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (!file) return;
            const kept = await send.run(() => uploadFile(file));
            if (kept) onChange(kept.id);
          }}
        />
        <label
          htmlFor={id}
          className="inline-flex cursor-pointer items-center gap-2 rounded-md border border-blue-700 bg-white px-3 py-1.5 font-semibold text-blue-700 hover:bg-blue-50 peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-brand-navy"
        >
          {send.busy && <Spinner />}
          {value ? "Remplacer" : "Joindre"}
          <span className="sr-only"> : {label}</span>
        </label>
      </div>
      {hint && <p className="text-xs text-slate-500">{hint}</p>}
      {send.error && (
        <p className="text-xs text-red-700" role="alert">
          {send.error}
        </p>
      )}
    </div>
  );
}

/** Something to check on a field, in yellow, until the line is saved. */
export function ToCheck({
  text,
  children,
}: {
  text?: string | null;
  children: ReactNode;
}) {
  if (!text) return children;
  return (
    <div className="rounded-md bg-amber-50 p-2 ring-1 ring-amber-300">
      {children}
      <p className="mt-1 text-xs text-amber-900">{text}</p>
    </div>
  );
}

function ItemField({
  id,
  column: c,
  value,
  onChange,
}: {
  id: string;
  column: ProfileColumn;
  value: string;
  onChange: (value: string) => void;
}) {
  if (c.type === "check")
    return (
      <label className="flex items-start gap-2 text-sm text-slate-800 @2xl/page:col-span-3">
        <input
          id={id}
          type="checkbox"
          className="mt-0.5"
          checked={value !== ""}
          onChange={(e) => onChange(e.target.checked ? "yes" : "")}
        />
        {c.label}
      </label>
    );
  if (c.type === "file")
    return (
      <FileField
        id={id}
        label={c.label}
        hint={c.hint}
        value={value}
        onChange={onChange}
      />
    );
  const described = c.hint ? `${id}-hint` : undefined;
  return (
    <div className={c.type === "area" ? "@2xl/page:col-span-3" : ""}>
      <Field label={c.label} htmlFor={id}>
        {c.type === "choice" ? (
          <Select
            id={id}
            aria-describedby={described}
            value={value}
            onChange={(e) => onChange(e.target.value)}
          >
            {!c.required && <option value="">Non précisé</option>}
            {c.required && value === "" && (
              <option value="">Choisissez…</option>
            )}
            {Object.entries(c.choices ?? {}).map(([k, words]) => (
              <option key={k} value={k}>
                {words}
              </option>
            ))}
          </Select>
        ) : c.type === "area" ? (
          <Textarea
            id={id}
            rows={2}
            placeholder={c.placeholder}
            aria-describedby={described}
            value={value}
            required={c.required}
            onChange={(e) => onChange(e.target.value)}
          />
        ) : (
          <Input
            id={id}
            type={c.type === "euros" ? "text" : (c.type ?? "text")}
            inputMode={c.type === "euros" ? "decimal" : undefined}
            placeholder={c.placeholder}
            aria-describedby={described}
            value={value}
            required={c.required}
            onChange={(e) => onChange(e.target.value)}
          />
        )}
      </Field>
    </div>
  );
}

/** One line of a profile list, added or changed: on the profile page, and in the « Ce qu'il
 * manque » window (ADR-048). Only the fields shown are sent: the others stay as they are. */
export function ItemForm({
  path,
  columns,
  item,
  start,
  notes = {},
  send,
  held = null,
  extra,
  onSaved,
  onCancel,
  cancelLabel = "Annuler",
  submitLabel = item ? "Enregistrer" : "Ajouter",
}: {
  path: string;
  columns: ProfileColumn[];
  item?: ProfileItem;
  /** What a photo or a file says of a new line (ADR-101), and what to check, by field. */
  start?: Record<string, unknown>;
  notes?: Record<string, string>;
  /** Where the line goes instead of ``path``. */
  send?: (line: Record<string, unknown>) => Promise<unknown>;
  /** A line counted by the CRM: only what it does not hold is typed here. */
  held?: Held | null;
  /** Sent with each line (the kind of a piece of information). */
  extra?: Record<string, string>;
  onSaved: () => void;
  onCancel?: () => void;
  cancelLabel?: string;
  submitLabel?: string;
}) {
  const prices = useSeesPrices();
  const fields = fieldsFor(columns, { prices, held });
  const [draft, setDraft] = useState<Record<string, string>>(() =>
    item || start ? draftOf(item ?? start ?? {}, fields) : emptyDraft(fields),
  );
  const save = useAction();
  const prefix = item ? `edit-${item.id}` : path;

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const wrong = unreadable(draft, fields);
    if (wrong) {
      save.setError(wrong);
      return;
    }
    // the server reads a whole line: what the CRM holds goes back as it was
    const kept =
      item && held?.fields === "count"
        ? payloadOf(draftOf(item, columns), columns)
        : {};
    const json = { ...kept, ...extra, ...payloadOf(draft, fields) };
    const done = await save.run(() =>
      send
        ? send(json)
        : item
          ? api(`${path}/${item.id}`, { method: "PUT", json })
          : api(path, { json }),
    );
    if (!done) return;
    if (!item) setDraft(emptyDraft(fields));
    onSaved();
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3" noValidate>
      <div
        className={`grid gap-3 @2xl/page:grid-cols-3 ${Object.keys(notes).length > 0 ? "items-start" : "items-end"}`}
      >
        {fields.map((c) => (
          <ToCheck key={c.key} text={notes[c.key]}>
            <ItemField
              id={`${prefix}-${c.key}`}
              column={c}
              value={draft[c.key] ?? ""}
              onChange={(v) => setDraft((d) => ({ ...d, [c.key]: v }))}
            />
          </ToCheck>
        ))}
      </div>
      {/* Hints sit under the whole grid: inside a field they would push it out of line. */}
      {fields
        .filter((c) => c.hint && c.type !== "file")
        .map((c) => (
          <p
            key={c.key}
            id={`${prefix}-${c.key}-hint`}
            className="text-xs text-slate-500"
          >
            {c.label} : {c.hint}
          </p>
        ))}
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          variant={item || start ? "primary" : "secondary"}
          busy={save.busy}
        >
          {submitLabel}
        </Button>
        {onCancel && (
          <Button type="button" variant="ghost" onClick={onCancel}>
            {cancelLabel}
          </Button>
        )}
      </div>
    </form>
  );
}
