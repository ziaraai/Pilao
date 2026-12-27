"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Alert, Button, buttonClass } from "@/components/ui";
import { UploadButton } from "@/components/upload";
import { api, API_URL } from "@/lib/api";
import { chosen, countText, savedText, withoutWord } from "@/lib/ask-form";
import { useAction } from "@/lib/hooks";
import { leftText } from "@/lib/to-fill";
import type { WordLineKind, WordRead, WordSaved } from "@/lib/types";

const LISTS: Record<WordLineKind, string> = {
  person: "Encadrement",
  staff: "Équipe",
  equipment: "Matériel",
  product: "Produit",
  reference: "Référence",
};

/**
 * « Faire remplir par quelqu'un » (US-4.14, ADR-101): a Word with yellow boxes, downloaded here
 * and sent by the company itself; given back filled, what it says is shown, unticked if need
 * be, then saved. `?word=1` opens the window (the assistant).
 */
export function AskSomeone({
  path,
  dossier = false,
  onSaved,
}: {
  /** `/profile/word`, or the one of a dossier. */
  path: string;
  dossier?: boolean;
  onSaved: () => void;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const asked = params.get("word") === "1";
  const [clicked, setClicked] = useState(false);
  return (
    <>
      <Button variant="secondary" onClick={() => setClicked(true)}>
        Faire remplir par quelqu&apos;un
      </Button>
      {(clicked || asked) && (
        <WordDialog
          path={path}
          dossier={dossier}
          onSaved={onSaved}
          onClose={() => {
            setClicked(false);
            if (asked)
              router.replace(withoutWord(pathname, params.toString()), {
                scroll: false,
              });
          }}
        />
      )}
    </>
  );
}

function WordDialog({
  path,
  dossier,
  onSaved,
  onClose,
}: {
  path: string;
  dossier: boolean;
  onSaved: () => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [read, setRead] = useState<WordRead | null>(null);
  const [saved, setSaved] = useState<WordSaved | null>(null);
  const send = useAction();
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);

  async function give(file: File) {
    const form = new FormData();
    form.append("file", file);
    const found = await send.run(() => api<WordRead>(path, { form }));
    if (!found) return;
    setSaved(null);
    setRead(found);
  }

  const left = leftText(saved?.left ?? []);
  return (
    <dialog
      ref={ref}
      aria-labelledby="ask-someone-title"
      onClose={onClose}
      className="w-[min(46rem,calc(100vw-2rem))] rounded-lg p-0 shadow-xl backdrop:bg-slate-900/50"
    >
      <div className="space-y-4 p-5">
        <h2
          id="ask-someone-title"
          className="text-lg font-bold text-brand-navy"
        >
          Faire remplir par quelqu&apos;un
        </h2>
        {saved && (
          <div className="space-y-2">
            <Alert tone={saved.failed.length > 0 ? "warning" : "ok"}>
              {savedText(saved)}
            </Alert>
            {saved.failed.length > 0 && (
              <ul className="list-inside list-disc text-sm text-red-800">
                {saved.failed.map((f, i) => (
                  <li key={i}>
                    {f.label} : {f.error}
                  </li>
                ))}
              </ul>
            )}
            {left && <Alert tone="warning">{left}</Alert>}
          </div>
        )}
        {read ? (
          <WordReview
            path={path}
            read={read}
            dossier={dossier}
            onBack={() => setRead(null)}
            onSaved={(done) => {
              setRead(null);
              setSaved(done);
              onSaved();
            }}
          />
        ) : (
          !saved && (
            <ol className="space-y-4">
              <li className="space-y-2">
                <h3 className="text-sm font-bold text-slate-900">
                  1. Téléchargez le Word et envoyez-le
                </h3>
                <p className="text-sm text-slate-700">
                  Il demande seulement ce qui manque. La personne remplit les
                  cases jaunes, puis vous le renvoie.
                </p>
                <a href={`${API_URL}${path}`} className={buttonClass()}>
                  Télécharger le Word
                </a>
              </li>
              <li className="space-y-2">
                <h3 className="text-sm font-bold text-slate-900">
                  2. Déposez le Word rempli
                </h3>
                <UploadButton
                  id="filled-word"
                  label="Lire le Word"
                  accept=".docx"
                  immediate
                  compact
                  title="Glissez le Word rempli ici"
                  hint="Pilao vous montre les réponses avant de les enregistrer."
                  pickLabel="Choisir le Word"
                  onFiles={(files) => void give(files[0])}
                />
                {send.busy && (
                  <p role="status" className="text-sm text-slate-700">
                    Lecture du Word…
                  </p>
                )}
              </li>
            </ol>
          )
        )}
        {send.error && <Alert tone="danger">{send.error}</Alert>}
        {!read && (
          <div className="border-t border-slate-200 pt-3">
            <Button variant="ghost" onClick={() => ref.current?.close()}>
              Fermer
            </Button>
          </div>
        )}
      </div>
    </dialog>
  );
}

function WordReview({
  path,
  read,
  dossier,
  onSaved,
  onBack,
}: {
  path: string;
  read: WordRead;
  dossier: boolean;
  onSaved: (done: WordSaved) => void;
  onBack: () => void;
}) {
  const [off, setOff] = useState<ReadonlySet<string>>(new Set());
  const [keep, setKeep] = useState(false);
  const save = useAction();
  const json = chosen(read, off, keep);
  const count = countText(json.answers.length, json.lines.length);
  const nothing = read.answers.length + read.lines.length === 0;
  const tick = (key: string) => ({
    type: "checkbox" as const,
    className: "mt-1",
    checked: !off.has(key),
    onChange: () =>
      setOff((now) => {
        const next = new Set(now);
        if (!next.delete(key)) next.add(key);
        return next;
      }),
  });

  return (
    <div className="space-y-4">
      {read.other && (
        <Alert tone="warning">
          Ce Word a été fait pour un autre dossier : vérifiez chaque réponse.
        </Alert>
      )}
      {nothing ? (
        <Alert tone="info">Rien de nouveau dans ce Word.</Alert>
      ) : (
        <p className="text-sm text-slate-700">
          Voici ce que dit le Word. Décochez ce que vous ne voulez pas garder.
        </p>
      )}
      {!nothing && (
        <ul
          aria-label="Réponses du Word"
          className="divide-y divide-slate-200 border-y border-slate-200 text-sm"
        >
          {read.answers.map((a) => (
            <li key={a.key} className="py-2">
              <label className="flex items-start gap-2">
                <input {...tick(`a:${a.key}`)} />
                <span className="min-w-0 break-words">
                  <span className="block font-semibold text-slate-900 first-letter:uppercase">
                    {a.label}
                  </span>
                  <span className="whitespace-pre-line">{a.answer}</span>
                  {a.current && (
                    <span className="block text-xs text-amber-900">
                      Remplace : {a.current}
                    </span>
                  )}
                </span>
              </label>
            </li>
          ))}
          {read.lines.map((line, i) => (
            <li key={i} className="py-2">
              <label className="flex items-start gap-2">
                <input {...tick(`l:${i}`)} />
                <span className="min-w-0 break-words">
                  <span className="block font-semibold text-slate-900">
                    {LISTS[line.kind]} : {line.name}
                  </span>
                  {line.into && (
                    <span className="block text-xs text-slate-600">
                      Complète la ligne de votre{" "}
                      {line.in_stock ? "stock" : "profil"}
                    </span>
                  )}
                  {line.changes.map((c) => (
                    <span key={c.label} className="block text-slate-700">
                      {c.label} : {c.after}
                      {c.before && (
                        <span className="text-xs text-amber-900">
                          {" "}
                          (remplace : {c.before})
                        </span>
                      )}
                    </span>
                  ))}
                </span>
              </label>
            </li>
          ))}
        </ul>
      )}
      {read.errors.length + read.unknown.length > 0 && (
        <div className="rounded-md bg-amber-50 p-3 text-sm text-amber-950 ring-1 ring-inset ring-amber-300">
          <p className="font-semibold">Pas enregistré, à saisir à la main :</p>
          <ul className="list-inside list-disc">
            {read.errors.map((e, i) => (
              <li key={`e${i}`}>
                {e.where} : {e.error}
              </li>
            ))}
            {read.unknown.map((u, i) => (
              <li key={`u${i}`}>
                {u.label ? `${u.label} : ` : ""}« {u.answer} » (question non
                reconnue)
              </li>
            ))}
          </ul>
        </div>
      )}
      {dossier && read.answers.some((a) => a.keep_in) && (
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-0.5"
            checked={keep}
            onChange={(e) => setKeep(e.target.checked)}
          />
          Garder aussi ces réponses pour les prochains dossiers
        </label>
      )}
      {save.error && <Alert tone="danger">{save.error}</Alert>}
      <div className="flex flex-wrap gap-2 border-t border-slate-200 pt-3">
        {!nothing && (
          <Button
            busy={save.busy}
            disabled={!count}
            onClick={async () => {
              const done = await save.run(() =>
                api<WordSaved>(`${path}/save`, { json }),
              );
              if (done) onSaved(done);
            }}
          >
            {count ? `Enregistrer ${count}` : "Enregistrer"}
          </Button>
        )}
        <Button variant="ghost" onClick={onBack}>
          {nothing ? "Retour" : "Annuler"}
        </Button>
      </div>
    </div>
  );
}
