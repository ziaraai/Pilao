"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useEffect, useRef, useState } from "react";

import { BIG, Panel } from "@/components/requests/panel";
import { Alert, Button, Loading, Textarea } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { linkApi } from "@/lib/link-api";
import { REQUEST_FILES, filesProblem, writeRequest } from "@/lib/requests";
import type { RequestAccess } from "@/lib/types";
import { acceptsFile } from "@/lib/upload";

/** « Décrivez votre besoin »: the client writes as they speak (ADR-095). */
export default function NewRequestPage() {
  return (
    <Suspense fallback={<Loading />}>
      <NewRequest />
    </Suspense>
  );
}

const SHORTEST = 10; // as the server

function NewRequest() {
  const router = useRouter();
  const trial = useSearchParams().get("essai");
  const [access, setAccess] = useState<RequestAccess | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const action = useAction();

  useEffect(() => {
    linkApi<RequestAccess>(
      `/client-requests/access${trial ? `?trial=${encodeURIComponent(trial)}` : ""}`,
    )
      .then(setAccess)
      .catch((err: unknown) => setFailed(errorMessage(err)));
  }, [trial]);

  if (failed) return <Alert tone="danger">{failed}</Alert>;
  if (!access) return <Loading />;
  if (!access.open)
    return (
      <Panel>
        <h1 className="text-xl font-bold">Bientôt ici</h1>
        <p className="mt-2 text-slate-700">
          Vous pourrez demander des devis aux entreprises de Pilao. Les demandes
          ne sont pas encore ouvertes.
        </p>
      </Panel>
    );

  function add(picked: File[]) {
    const all = [...files];
    for (const file of picked)
      if (!all.some((f) => f.name === file.name && f.size === file.size))
        all.push(file);
    const refused = all.find(
      (f) => !acceptsFile(f.name, f.type, REQUEST_FILES.accept),
    );
    const wrong = refused
      ? `${refused.name} : seulement un PDF, un Word ou une photo.`
      : filesProblem(all);
    setProblem(wrong);
    if (!wrong) setFiles(all);
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (text.trim().length < SHORTEST)
      return setProblem("Décrivez votre besoin en une phrase au moins.");
    setProblem(null);
    const made = await action.run(() => writeRequest(text, files, trial));
    if (made) router.push(`/demande/${made.token}`);
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold text-balance">
          Décrivez votre besoin, les entreprises viennent à vous
        </h1>
        <p className="mt-2 text-slate-700">
          Écrivez comme vous parlez. Pilao lit votre demande, la prépare, et
          vous la relisez avant qu&apos;elle parte.
        </p>
      </div>
      <Panel>
        <label htmlFor="need" className="block font-semibold">
          Votre demande
        </label>
        <Textarea
          id="need"
          rows={8}
          maxLength={6000}
          className="mt-2 text-base leading-7"
          placeholder="ex. Je cherche une entreprise pour le nettoyage de notre école à Saint-Étienne : 12 classes, environ 1 200 m², tous les soirs après 18 h, à partir du 1er mars. Et les vitres deux fois par an."
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <ul className="mt-3 space-y-1 text-sm">
          {files.map((f, i) => (
            <li
              key={`${f.name}${f.size}`}
              className="flex items-center justify-between gap-3 rounded-md bg-slate-50 px-3 py-2 ring-1 ring-inset ring-slate-200"
            >
              <span className="min-w-0 truncate">{f.name}</span>
              <button
                type="button"
                className="shrink-0 text-red-700 underline"
                aria-label={`Retirer ${f.name}`}
                onClick={() => setFiles(files.filter((_, j) => j !== i))}
              >
                Retirer
              </button>
            </li>
          ))}
        </ul>
        <input
          ref={picker}
          type="file"
          multiple
          className="sr-only"
          tabIndex={-1}
          aria-label="Photos et documents"
          onChange={(e) => {
            add([...(e.target.files ?? [])]);
            e.target.value = "";
          }}
        />
        <Button
          type="button"
          variant="secondary"
          className="mt-3 min-h-11"
          onClick={() => picker.current?.click()}
        >
          Ajouter des photos ou un document
        </Button>
        <p className="mt-2 text-xs text-slate-500">
          Facultatif : {REQUEST_FILES.most} fichiers au plus (photo, PDF, Word).
        </p>
      </Panel>
      {(problem ?? action.error) && (
        <Alert tone="danger">{problem ?? action.error}</Alert>
      )}
      <Button type="submit" busy={action.busy} className={BIG}>
        Continuer
      </Button>
      <div className="space-y-2 text-center text-sm text-slate-600">
        <p>
          Gratuit. Cinq devis au plus, pas d&apos;appels de démarchage&nbsp;:
          votre téléphone et votre e-mail ne vont qu&apos;à l&apos;entreprise
          dont vous acceptez le devis, ou à qui vous posez une question.
        </p>
        <p>
          Aujourd&apos;hui :{" "}
          {access.trades.map((t) => t.label.toLowerCase()).join(", ")}.
        </p>
      </div>
    </form>
  );
}
