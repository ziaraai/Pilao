"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ImportReview } from "@/components/crm/import-review";
import { FileContent } from "@/components/file-content";
import { PaidButton } from "@/components/paid-button";
import {
  Alert,
  Button,
  Card,
  Loading,
  PageTitle,
  Spinner,
} from "@/components/ui";
import { api } from "@/lib/api";
import { downloadFile } from "@/lib/files";
import { useAction, useApi } from "@/lib/hooks";
import type { FileView, QuoteImport } from "@/lib/types";

/** The file as it was deposited, beside what was read of it. */
function Original({ item }: { item: QuoteImport }) {
  const file = useApi<FileView>(`/files/${item.file_id}/view`);
  const download = useAction();
  return (
    <Card
      title="Le fichier déposé"
      color="slate"
      actions={
        <Button
          variant="ghost"
          busy={download.busy}
          onClick={() => download.run(() => downloadFile(item.file_id))}
        >
          Télécharger
        </Button>
      }
    >
      {file.error && <Alert tone="danger">{file.error}</Alert>}
      {download.error && <Alert tone="danger">{download.error}</Alert>}
      {file.data ? (
        <div className="h-[75vh] min-h-96">
          <FileContent file={file.data} />
        </div>
      ) : (
        !file.error && <Loading />
      )}
    </Card>
  );
}

/** One quote imported (ADR-080): read, then checked beside its file. */
export default function ImportPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const loaded = useApi<QuoteImport>(
    `/crm/quote-imports/${id}`,
    (i) => i.status === "reading",
  );
  const [byHand, setByHand] = useState(false);
  const again = useAction();
  const item = loaded.data;
  const saved = item?.status === "saved" ? item.quote_id : null;
  useEffect(() => {
    if (saved) router.replace(`/crm/devis/${saved}`);
  }, [saved, router]);

  if (loaded.error && !item) return <Alert tone="danger">{loaded.error}</Alert>;
  if (!item || saved) return <Loading />;
  const typed = item.status === "ready" || (item.status === "error" && byHand);

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <p>
        <Link
          href="/crm/devis/importer"
          className="text-sm text-brand-navy underline"
        >
          ← Importer un devis
        </Link>
      </p>
      <PageTitle
        title="Devis importé"
        subtitle={item.filename}
        icon="quotes"
        color="green"
      />
      {item.status === "reading" && (
        <Alert tone="info">
          <span className="flex items-center gap-3">
            <Spinner /> Pilao lit votre devis : quelques secondes. Vous pouvez
            quitter cette page, il vous attendra dans « À relire ».
          </span>
        </Alert>
      )}
      {item.status === "error" && !byHand && (
        <div className="space-y-3">
          <Alert tone="danger">{item.error}</Alert>
          <div className="flex flex-wrap gap-2">
            <PaidButton
              action="quote_import"
              label="Relancer la lecture"
              busy={again.busy}
              onClick={() =>
                again.run(async () => {
                  loaded.setData(
                    await api<QuoteImport>(`/crm/quote-imports/${id}/read`, {
                      method: "POST",
                    }),
                  );
                  loaded.reload();
                })
              }
            />
            <Button variant="secondary" onClick={() => setByHand(true)}>
              Saisir à la main
            </Button>
          </div>
          {again.error && <Alert tone="danger">{again.error}</Alert>}
        </div>
      )}
      {item.status === "ready" && item.photo && (
        <Alert tone="info">
          Devis lu sur une photo : comparez chaque chiffre avec l&apos;image.
        </Alert>
      )}
      <div
        className={
          typed
            ? "grid items-start gap-6 @5xl/page:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]"
            : ""
        }
      >
        {typed && (
          <ImportReview
            item={item}
            onSaved={(q) => router.replace(`/crm/devis/${q.id}`)}
            onDropped={() => router.replace("/crm/devis/importer")}
          />
        )}
        <div className={typed ? "@5xl/page:sticky @5xl/page:top-4" : ""}>
          <Original key={item.status} item={item} />
        </div>
      </div>
    </div>
  );
}
