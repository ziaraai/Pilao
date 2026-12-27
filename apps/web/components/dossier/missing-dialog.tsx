"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { CompanyIdentity } from "@/components/profile/company-identity";
import { ItemForm } from "@/components/profile/item-form";
import { QuickRead } from "@/components/profile/quick-read";
import { Button } from "@/components/ui";
import { type Drawer, KIND_META, dialogIntro } from "@/lib/missing";
import {
  CERTIFICATION_COLUMNS,
  EQUIPMENT_COLUMNS,
  HUMAN_RESOURCE_COLUMNS,
  PRODUCT_COLUMNS,
  REFERENCE_COLUMNS,
} from "@/lib/profile-columns";
import { READS } from "@/lib/quick-read";

const LISTS = {
  staff: { path: "/profile/human-resources", columns: HUMAN_RESOURCE_COLUMNS },
  equipment: { path: "/profile/equipment", columns: EQUIPMENT_COLUMNS },
  product: { path: "/profile/products", columns: PRODUCT_COLUMNS },
  certification: {
    path: "/profile/certifications",
    columns: CERTIFICATION_COLUMNS,
  },
  reference: { path: "/profile/references", columns: REFERENCE_COLUMNS },
} as const;

/**
 * What a dossier misses (ADR-048, ADR-100): add a company's datum to the profile without leaving the
 * dossier. A native modal ``<dialog>`` (the focus stays inside, Échap closes it). What is
 * added serves every dossier; ``onSaved`` then completes the sentences that needed it.
 */
export function AddToProfileDialog({
  kind,
  markerText,
  onClose,
  onSaved,
}: {
  kind: Drawer;
  /** ``null``: no sentence of the memoir waits for it. */
  markerText: string | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);
  const meta = KIND_META[kind];
  const read = kind === "equipment" || kind === "product" ? kind : null;
  const [reading, setReading] = useState(false);
  const list = kind in LISTS ? LISTS[kind as keyof typeof LISTS] : null;

  return (
    <dialog
      ref={ref}
      aria-labelledby="missing-dialog-title"
      onClose={onClose}
      className="w-[min(44rem,calc(100vw-2rem))] rounded-lg p-0 shadow-xl backdrop:bg-slate-900/50"
    >
      <div className="space-y-3 p-5">
        <h2
          id="missing-dialog-title"
          className="text-lg font-bold text-brand-navy"
        >
          {meta.icon} {meta.button ?? "Compléter"}
        </h2>
        <p className="text-sm text-slate-700">{dialogIntro(markerText)}</p>
        {read && !reading && (
          <Button variant="secondary" onClick={() => setReading(true)}>
            {READS[read].button}
          </Button>
        )}
        {read && reading && (
          <QuickRead
            kind={read}
            open
            onClose={() => setReading(false)}
            onSaved={onSaved}
          />
        )}
        {list && !reading && (
          <ItemForm path={list.path} columns={list.columns} onSaved={onSaved} />
        )}
        {kind === "identity" && <CompanyIdentity onSaved={onSaved} />}
        {(kind === "staff" || kind === "equipment") && (
          <p className="text-sm">
            <Link
              href="/profil?onglet=moyens"
              className="font-semibold text-sky-800 underline"
            >
              Importer un fichier Excel
            </Link>
          </p>
        )}
        <div className="flex flex-wrap gap-2 border-t border-slate-200 pt-3">
          {markerText && (
            <Button variant="secondary" onClick={onSaved}>
              J&apos;ai déjà cette donnée dans mon profil
            </Button>
          )}
          <Button variant="ghost" onClick={() => ref.current?.close()}>
            Fermer
          </Button>
        </div>
      </div>
    </dialog>
  );
}
