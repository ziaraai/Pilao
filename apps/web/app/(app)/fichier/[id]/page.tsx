"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import {
  Alert,
  Button,
  buttonClass,
  Empty,
  Loading,
  PageTitle,
} from "@/components/ui";
import { API_URL } from "@/lib/api";
import { downloadFile, pageAsked } from "@/lib/files";
import { useAction, useApi } from "@/lib/hooks";
import type { FileView } from "@/lib/types";

const TRIES = 5; // the server draws a few pages at a time: the others wait their turn
const AGAIN = 1500; // ms

/** One page of a PDF. Its height is kept from the start: the page asked for stays in place. */
function Page({
  fileId,
  number,
  wanted,
}: {
  fileId: string;
  number: number;
  wanted: boolean;
}) {
  const [tries, setTries] = useState(0);
  const [state, setState] = useState<"wait" | "shown" | "failed">("wait");
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (wanted) box.current?.scrollIntoView({ block: "start" });
  }, [wanted, state]);
  return (
    <div
      ref={box}
      id={`page-${number}`}
      className="scroll-mt-20 overflow-hidden rounded-md bg-white shadow-sm ring-1 ring-slate-200"
    >
      {state === "failed" ? (
        <div className="p-4">
          <Alert tone="warning">
            La page {number} ne s&apos;affiche pas : téléchargez le fichier.
          </Alert>
        </div>
      ) : (
        // eslint-disable-next-line @next/next/no-img-element -- drawn by the API, for this account only
        <img
          key={tries}
          src={`${API_URL}/files/${fileId}/pages/${number}`}
          alt={`Page ${number}`}
          loading={wanted ? "eager" : "lazy"}
          className={`w-full ${state === "wait" ? "aspect-[210/297]" : ""}`}
          onLoad={() => setState("shown")}
          onError={() => {
            if (tries + 1 >= TRIES) setState("failed");
            else setTimeout(() => setTries(tries + 1), AGAIN);
          }}
        />
      )}
      <p className="border-t border-slate-100 py-1 text-center text-xs text-slate-600">
        Page {number}
      </p>
    </div>
  );
}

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
      {f.note && <Alert tone="warning">{f.note}</Alert>}
      {f.shown === "pages" && (
        <div className="mx-auto max-w-4xl space-y-4">
          {Array.from({ length: f.pages ?? 0 }, (_, i) => (
            <Page
              key={i}
              fileId={id}
              number={i + 1}
              wanted={wanted === i + 1}
            />
          ))}
        </div>
      )}
      {f.shown === "image" && f.url && (
        // eslint-disable-next-line @next/next/no-img-element -- signed storage URL
        <img
          src={f.url}
          alt={name}
          className="mx-auto max-w-full rounded-md ring-1 ring-slate-200"
        />
      )}
      {f.shown === "text" && (
        <div className="mx-auto max-w-4xl space-y-4">
          <Alert tone="info">
            Voici le texte de ce fichier. Téléchargez-le pour le voir avec sa
            mise en page.
          </Alert>
          {f.texts.map((t) => (
            <pre
              key={t.page}
              className="rounded-md bg-white p-5 font-sans text-sm leading-relaxed whitespace-pre-wrap text-slate-800 ring-1 ring-slate-200 [overflow-wrap:anywhere]"
            >
              {t.text}
            </pre>
          ))}
        </div>
      )}
      {f.shown === "none" && !f.note && (
        <Empty>
          Ce fichier ne s&apos;affiche pas dans Pilao : téléchargez-le.
        </Empty>
      )}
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
