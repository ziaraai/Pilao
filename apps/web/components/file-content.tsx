"use client";

import dynamic from "next/dynamic";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { ImageReader } from "@/components/reader/image";
import { Alert, Button, Empty, Loading } from "@/components/ui";
import { API_URL } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { WorkbookData } from "@/lib/sheet";
import type { FileView } from "@/lib/types";

// asked for when such a file opens
const PdfReader = dynamic(() => import("@/components/reader/pdf"), {
  ssr: false,
  loading: Loading,
});
const SheetReader = dynamic(() => import("@/components/reader/sheet"), {
  ssr: false,
  loading: Loading,
});

const TRIES = 5; // the server draws a few pages at a time: the others wait their turn
const AGAIN = 1500; // ms

/** One page of a PDF drawn by the server, for a browser too old for the reader. Its height is kept from the start: the page asked for stays in place. */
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
      className="overflow-hidden rounded-md bg-white shadow-sm ring-1 ring-slate-200"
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

/** Without a reader: it scrolls in the place of the reader. */
function Plain({ children }: { children: ReactNode }) {
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl space-y-4">{children}</div>
    </div>
  );
}

function Texts({ texts }: { texts: FileView["texts"] }) {
  return (
    <Plain>
      <Alert tone="info">
        Voici le texte de ce fichier. Téléchargez-le pour le voir avec sa mise
        en page.
      </Alert>
      {texts.map((t) => (
        <pre
          key={t.page}
          className="rounded-md bg-white p-5 font-sans text-sm leading-relaxed whitespace-pre-wrap text-slate-800 ring-1 ring-slate-200 [overflow-wrap:anywhere]"
        >
          {t.text}
        </pre>
      ))}
    </Plain>
  );
}

function Again({ why, onAgain }: { why: string; onAgain: () => void }) {
  return (
    <Plain>
      <Alert tone="warning">{why}</Alert>
      <Button variant="secondary" onClick={onAgain}>
        Réessayer
      </Button>
    </Plain>
  );
}

type Shown = { file: FileView; wanted: number | null; primary: boolean };

function Sheets({ file: f, wanted, primary }: Shown) {
  const book = useApi<WorkbookData>(`/files/${f.id}/workbook`);
  if (book.data && book.data.sheets.length > 0)
    return (
      <SheetReader
        book={book.data}
        name={f.filename}
        wanted={wanted}
        primary={primary}
      />
    );
  if (book.data) return <Empty>Ce classeur est vide.</Empty>;
  if (!book.error) return <Loading />;
  if (f.texts.length > 0 && book.status !== 503)
    return <Texts texts={f.texts} />;
  return <Again why={book.error} onAgain={book.reload} />;
}

/** A PDF, or a Word through the PDF made of it. */
function Pages({ file: f, wanted, primary }: Shown) {
  const [failed, setFailed] = useState<{ busy: boolean } | null>(null);
  if (!failed)
    return (
      <PdfReader
        fileId={f.id}
        name={f.filename}
        wanted={wanted}
        primary={primary}
        preparing={f.shown === "word" ? "Préparation du document…" : undefined}
        onFail={(err) =>
          setFailed({ busy: (err as { status?: number }).status === 503 })
        }
      />
    );
  if (f.shown === "word") {
    if (f.texts.length > 0 && !failed.busy) return <Texts texts={f.texts} />;
    return (
      <Again
        why={
          failed.busy
            ? "D'autres fichiers sont en cours d'ouverture."
            : "Ce document ne s'ouvre pas ici : téléchargez-le."
        }
        onAgain={() => setFailed(null)}
      />
    );
  }
  return (
    <Plain>
      {Array.from({ length: f.pages ?? 0 }, (_, i) => (
        <Page key={i} fileId={f.id} number={i + 1} wanted={wanted === i + 1} />
      ))}
    </Plain>
  );
}

/** What a file holds, on the screen: its pages, its sheets, its picture or its text. It takes
 * the height of what holds it. */
export function FileContent({
  file: f,
  wanted = null,
  primary = false,
}: {
  file: FileView;
  /** The page, or the sheet, to show first. */
  wanted?: number | null;
  /** The file is the page itself, nothing is written beside it. */
  primary?: boolean;
}) {
  const shown = { file: f, wanted, primary };
  if (f.shown === "pages" || f.shown === "word")
    return <Pages key={f.id} {...shown} />;
  if (f.shown === "sheets") return <Sheets key={f.id} {...shown} />;
  if (f.shown === "image" && f.url)
    return (
      <ImageReader
        url={f.url}
        name={f.filename.split("/").pop() ?? f.filename}
      />
    );
  if (f.shown === "text") return <Texts texts={f.texts} />;
  return f.note ? (
    <Alert tone="warning">{f.note}</Alert>
  ) : (
    <Empty>Ce fichier ne s&apos;affiche pas dans Pilao : téléchargez-le.</Empty>
  );
}
