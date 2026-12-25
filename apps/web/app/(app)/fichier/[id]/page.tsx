"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { FileContent } from "@/components/file-content";
import { Icon } from "@/components/icon";
import { Alert, Button, buttonClass, Loading } from "@/components/ui";
import { downloadFile, pageAsked } from "@/lib/files";
import { useAction, useApi } from "@/lib/hooks";
import type { FileView } from "@/lib/types";

// « ouvre le devis » shows its PDF: its page, where it is changed, is one touch away (ADR-092)
const PAGES: Partial<Record<string, string>> = {
  quote: "Page du devis",
  invoice: "Page de la facture",
  order: "Page de la commande",
};

/** A file opened on the screen (ADR-082): from the list of the pieces, or by the assistant. */
function OpenedFile() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const wanted = pageAsked(useSearchParams().get("page"));
  const file = useApi<FileView>(`/files/${id}/view`);
  const download = useAction();
  const f = file.data;

  if (file.error && !f) return <Alert tone="danger">{file.error}</Alert>;
  if (!f) return <Loading />;
  const name = f.filename.split("/").pop() ?? f.filename;
  const drawn = f.shown !== "none";
  const pageName = f.record && PAGES[f.record.kind];
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-x-3">
        <Button
          variant="ghost"
          className="-ml-3"
          onClick={() =>
            window.history.length > 1 ? router.back() : router.push("/accueil")
          }
        >
          ← Retour
        </Button>
        <h1
          title={f.filename}
          className="min-w-0 flex-1 truncate text-lg font-bold text-brand-navy"
        >
          {name}
        </h1>
        <div className="flex shrink-0 gap-2">
          {f.record && pageName && (
            <Link href={f.record.href} className={buttonClass("secondary")}>
              {pageName}
            </Link>
          )}
          {f.url && (
            <a
              href={f.url}
              target="_blank"
              rel="noreferrer"
              className={buttonClass("secondary", "@max-2xl/page:hidden")}
            >
              Ouvrir dans un onglet
            </a>
          )}
          <Button
            aria-label="Télécharger"
            busy={download.busy}
            onClick={() => download.run(() => downloadFile(id))}
          >
            <Icon name="download" />
            <span className="@max-md/page:hidden">Télécharger</span>
          </Button>
        </div>
      </div>
      {download.error && <Alert tone="danger">{download.error}</Alert>}
      <div
        className={
          drawn
            ? "h-[calc(100dvh-10rem)] min-h-96 lg:h-[calc(100dvh-8.5rem)]"
            : ""
        }
      >
        <FileContent file={f} wanted={wanted} primary />
      </div>
    </div>
  );
}

export default function FilePage() {
  return (
    <Suspense>
      <OpenedFile />
    </Suspense>
  );
}
