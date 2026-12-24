"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { FileContent } from "@/components/file-content";
import {
  Alert,
  Button,
  buttonClass,
  Loading,
  PageTitle,
} from "@/components/ui";
import { downloadFile, pageAsked } from "@/lib/files";
import { useAction, useApi } from "@/lib/hooks";
import type { FileView } from "@/lib/types";

/** A file opened on the screen (ADR-077): from the list of the pieces, or by the assistant. */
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
  return (
    <div className="space-y-5">
      <Button
        variant="ghost"
        onClick={() =>
          window.history.length > 1 ? router.back() : router.push("/accueil")
        }
      >
        ← Retour
      </Button>
      <PageTitle
        title={name}
        subtitle={
          f.pages ? `${f.pages} page${f.pages > 1 ? "s" : ""}` : undefined
        }
        icon="documents"
        color="blue"
        actions={
          <div className="flex flex-wrap gap-2">
            {f.url && (
              <a
                href={f.url}
                target="_blank"
                rel="noreferrer"
                className={buttonClass("secondary")}
              >
                Ouvrir dans un onglet
              </a>
            )}
            <Button
              busy={download.busy}
              onClick={() => download.run(() => downloadFile(id))}
            >
              Télécharger
            </Button>
          </div>
        }
      />
      {download.error && <Alert tone="danger">{download.error}</Alert>}
      <FileContent file={f} wanted={wanted} />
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
