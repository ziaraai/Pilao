"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { DropImport } from "@/components/crm/import-review";
import {
  Alert,
  Badge,
  Button,
  Card,
  PageTitle,
  tableRow,
} from "@/components/ui";
import { UploadButton } from "@/components/upload";
import { api } from "@/lib/api";
import { useMe } from "@/lib/auth";
import { missing, withPrice } from "@/lib/credits";
import { useAction, useApi, useLeaveWarning } from "@/lib/hooks";
import { isPhoto, lightPhoto } from "@/lib/photos";
import { IMPORT_ACCEPT, importLine, quotesIn } from "@/lib/quote-import";
import type { QuoteImport } from "@/lib/types";

const STATUS = {
  reading: { tone: "info", label: "Lecture en cours" },
  ready: { tone: "warning", label: "À vérifier" },
  error: { tone: "danger", label: "Lecture non aboutie" },
  saved: { tone: "ok", label: "Enregistré" },
} as const;

/** « Importer un devis » (ADR-080): the files dropped, and those still to check. */
export default function ImportQuotesPage() {
  const router = useRouter();
  const { me, refresh } = useMe();
  const waiting = useApi<QuoteImport[]>("/crm/quote-imports", (items) =>
    items.some((i) => i.status === "reading"),
  );
  const [sending, setSending] = useState<string | null>(null);
  const [dropping, setDropping] = useState<string | null>(null);
  const send = useAction();
  useLeaveWarning(send.busy);
  const price = me.credits?.prices.quote_import ?? 0;
  const short = me.credits
    ? missing(price, me.credits.total, me.support_email)
    : null;

  async function deposit(files: File[]) {
    const quotes = quotesIn(files);
    const last = await send.run(async () => {
      let made: QuoteImport | null = null;
      for (const [i, group] of quotes.entries()) {
        setSending(
          quotes.length > 1
            ? `Envoi du devis ${i + 1} sur ${quotes.length}…`
            : "Envoi du devis…",
        );
        const form = new FormData();
        for (const file of group)
          form.append("files", isPhoto(file) ? await lightPhoto(file) : file);
        made = await api<QuoteImport>("/crm/quote-imports", { form });
      }
      return made;
    });
    setSending(null);
    refresh(); // the credits spent
    if (last && quotes.length === 1)
      router.push(`/crm/devis/importer/${last.id}`);
    else waiting.reload();
  }

  const items = waiting.data ?? [];
  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <p>
        <Link href="/crm/devis" className="text-sm text-brand-navy underline">
          ← Tous les devis
        </Link>
      </p>
      <PageTitle
        title="Importer un devis"
        intro="Un devis fait avant Pilao : Pilao le lit, vous vérifiez, puis il est rangé dans vos devis avec son client."
        icon="quotes"
        color="green"
      />
      <Card title="Déposer le devis" color="green">
        <div className="space-y-3">
          <UploadButton
            id="import-files"
            label={withPrice("Lire le devis", price)}
            accept={IMPORT_ACCEPT}
            multiple
            camera
            busy={send.busy}
            onFiles={(files) => void deposit(files)}
            title="Glissez le devis ici"
            hint="Excel, PDF, Word ou photo. Plusieurs photos ensemble : les pages d'un même devis."
          />
          {sending && (
            <p role="status" className="text-sm text-slate-700">
              {sending}
            </p>
          )}
          {send.error && <Alert tone="danger">{send.error}</Alert>}
          {short && <Alert tone="warning">{short}</Alert>}
        </div>
      </Card>

      {waiting.error && <Alert tone="danger">{waiting.error}</Alert>}
      {items.length > 0 && (
        <Card title={`À relire (${items.length})`} color="amber" flush>
          <ul>
            {items.map((i) => (
              <li
                key={i.id}
                className={`flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3 ${tableRow}`}
              >
                <div className="min-w-0 flex-1 basis-60">
                  <p className="truncate text-sm font-semibold text-slate-900">
                    {importLine(i.found) || i.filename}
                  </p>
                  <p className="truncate text-xs text-slate-600">
                    {i.error ?? i.filename}
                  </p>
                </div>
                <Badge tone={STATUS[i.status].tone}>
                  {STATUS[i.status].label}
                </Badge>
                <Link
                  href={`/crm/devis/importer/${i.id}`}
                  className="text-sm font-semibold text-brand-navy underline"
                >
                  {i.status === "ready" ? "Vérifier" : "Ouvrir"}
                </Link>
                {i.status !== "reading" && (
                  <Button
                    variant="ghost"
                    aria-label={`Ne pas importer ${i.filename}`}
                    onClick={() => setDropping(i.id)}
                  >
                    Supprimer
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
      {dropping && (
        <DropImport
          id={dropping}
          onClose={() => setDropping(null)}
          onDropped={waiting.reload}
        />
      )}
    </div>
  );
}
