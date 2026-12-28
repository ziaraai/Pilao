"use client";

import Link from "next/link";
import { type ReactNode, useState } from "react";

import { useSeesPrices } from "@/components/prices-only";
import { ExcelImport, TemplateLink } from "@/components/profile/excel-import";
import { ItemForm } from "@/components/profile/item-form";
import { QuickRead } from "@/components/profile/quick-read";
import { DeleteButton } from "@/components/delete-button";
import {
  Alert,
  Badge,
  Button,
  buttonClass,
  Card,
  Empty,
  tableRow,
} from "@/components/ui";
import { api } from "@/lib/api";
import { useMe } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import type { Tone } from "@/lib/labels";
import { hasModule } from "@/lib/modules";
import {
  detailsOf,
  heldElsewhere,
  type ProfileColumn,
} from "@/lib/profile-lists";
import { READS } from "@/lib/quick-read";
import type { ProfileItem, ReadKind } from "@/lib/types";

/**
 * One list of the profile (US-1.3, ADR-099): who leads the work, the staff, the machines, the
 * products, the certificates, the references, other information. A line says what is known in
 * a few words; « Modifier » opens its fields in place. A line that comes from the CRM says so
 * and is changed there.
 */
export function ProfileList({
  title,
  path,
  columns,
  emptyText,
  add,
  onChange,
  intro,
  excel,
  read,
  extra,
  nameOf = (item) => String(item[columns[0].key] ?? ""),
  badgeOf,
}: {
  title: string;
  path: string;
  columns: ProfileColumn[];
  emptyText: string;
  /** The button that opens the form: « Ajouter une personne ». */
  add: string;
  onChange: () => void;
  intro?: ReactNode;
  /** Excel template and import: the noun for the report, and the id of the drop zone. */
  excel?: { what: string; id: string };
  /** A line can be read from a photo or a file (ADR-101). */
  read?: ReadKind;
  /** Sent with each line, and the lines shown are the ones that hold it. */
  extra?: Record<string, string>;
  nameOf?: (item: ProfileItem) => string;
  badgeOf?: (item: ProfileItem) => { label: string; tone: Tone } | null;
}) {
  const { me } = useMe();
  const crm = hasModule(me.modules, "crm");
  const prices = useSeesPrices();
  const list = useApi<ProfileItem[]>(path);
  const [editing, setEditing] = useState<string | null>(null);
  const [adding, setAdding] = useState<"typed" | "read" | null>(null);
  const items = list.data?.filter((item) =>
    Object.entries(extra ?? {}).every(([key, value]) => item[key] === value),
  );
  const shown = columns.filter((c) => prices || !c.prices);
  const files = columns.filter((c) => c.type === "file");
  const changed = () => {
    list.reload();
    onChange();
  };

  return (
    <Card
      title={title}
      color="brand"
      actions={excel ? <TemplateLink path={path} /> : undefined}
    >
      <div className="space-y-4">
        {intro && <p className="text-sm text-slate-700">{intro}</p>}
        {excel && (
          <ExcelImport
            id={excel.id}
            path={path}
            what={excel.what}
            onImported={changed}
          />
        )}
        {list.error && <Alert tone="danger">{list.error}</Alert>}
        {items && items.length === 0 && <Empty>{emptyText}</Empty>}
        {items && items.length > 0 && (
          <ul className="-mx-5 border-y border-slate-200" aria-label={title}>
            {items.map((item) => {
              const name = nameOf(item);
              const held = heldElsewhere(item, crm);
              const badge = badgeOf?.(item);
              const details = detailsOf(item, shown);
              return (
                <li key={item.id} className={`px-5 py-2.5 ${tableRow}`}>
                  <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
                    <div className="min-w-0 flex-1 basis-64 text-sm">
                      <p className="flex flex-wrap items-center gap-2 font-semibold text-slate-900">
                        <span className="min-w-0 break-words">{name}</span>
                        {held && <Badge tone="info">{held.label}</Badge>}
                        {badge && (
                          <Badge tone={badge.tone}>{badge.label}</Badge>
                        )}
                      </p>
                      {details.length > 0 && (
                        <p className="break-words text-slate-700">
                          {details.join(" · ")}
                        </p>
                      )}
                      {files.map((c) =>
                        item[c.key] ? (
                          <Link
                            key={c.key}
                            href={`/fichier/${String(item[c.key])}`}
                            className="mr-3 font-semibold text-sky-800 underline"
                          >
                            {c.label}
                          </Link>
                        ) : null,
                      )}
                    </div>
                    <div className="flex flex-wrap items-center">
                      {held?.change && (
                        <Link href={held.href} className={buttonClass("ghost")}>
                          {held.change}
                        </Link>
                      )}
                      {held?.fields !== "all" && (
                        <Button
                          variant="ghost"
                          aria-label={`Modifier ${name}`}
                          aria-expanded={editing === item.id}
                          onClick={() =>
                            setEditing((id) =>
                              id === item.id ? null : item.id,
                            )
                          }
                        >
                          {held?.fields === "count" ? "Précisions" : "Modifier"}
                        </Button>
                      )}
                      <DeleteButton
                        variant="ghost"
                        ariaLabel={`Supprimer ${name}`}
                        title={`Supprimer « ${name} » ?`}
                        onConfirm={async () => {
                          await api(`${path}/${item.id}`, { method: "DELETE" });
                          changed();
                        }}
                      >
                        <p>
                          Cette ligne quitte votre profil : vos prochains
                          mémoires et documents ne la citeront plus.
                        </p>
                      </DeleteButton>
                    </div>
                  </div>
                  {editing === item.id && (
                    <div className="mt-3 rounded-md bg-sky-50 p-4 ring-1 ring-inset ring-sky-200">
                      <ItemForm
                        path={path}
                        columns={columns}
                        item={item}
                        held={held}
                        onSaved={() => {
                          setEditing(null);
                          changed();
                        }}
                        onCancel={() => setEditing(null)}
                      />
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        {read && (
          <QuickRead
            kind={read}
            open={adding === "read"}
            onClose={() => setAdding(null)}
            onSaved={changed}
          />
        )}
        {adding === "typed" && (
          <ItemForm
            path={path}
            columns={columns}
            extra={extra}
            onSaved={() => {
              setAdding(null);
              changed();
            }}
            onCancel={() => setAdding(null)}
          />
        )}
        {adding === null && (
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => setAdding("typed")}>
              {add}
            </Button>
            {read && (
              <Button variant="secondary" onClick={() => setAdding("read")}>
                {READS[read].button}
              </Button>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}
