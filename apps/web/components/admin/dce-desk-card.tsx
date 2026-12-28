"use client";

import { useState } from "react";

import { useQuestion } from "@/components/dialog";
import { Alert, Button, Card } from "@/components/ui";
import { useAdminAction, useAdminApi } from "@/lib/admin-auth";
import { api, apiDone } from "@/lib/api";
import { DESK_PROGRAM_URL, deskKeyLine } from "@/lib/dce-library";
import type { AdminDceDeskKey } from "@/lib/types";

const STEPS = [
  "Téléchargez le programme, puis ouvrez-le. Rien à installer.",
  "Windows ne le connaît pas encore : cliquez sur « Informations complémentaires », puis « Exécuter quand même ».",
  "Créez la clé ici et collez-la dans le programme, une seule fois.",
  "Cliquez sur « Commencer » et tapez le code de chaque image. Le programme télécharge les fichiers, les envoie ici et ouvre l'annonce suivante.",
];

/** The key, once: it cannot be shown again. */
function NewKey({ value, onDone }: { value: string; onDone: () => void }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="space-y-3 rounded-md bg-green-50 px-4 py-3 text-sm text-green-900 ring-1 ring-green-200 ring-inset">
      <p className="font-semibold">
        Votre clé. Copiez-la maintenant : elle ne sera plus affichée.
      </p>
      <code
        data-testid="dce-desk-key"
        className="block rounded bg-white px-2 py-1.5 font-mono break-all text-brand-navy select-all"
      >
        {value}
      </code>
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          onClick={() =>
            navigator.clipboard
              ?.writeText(value)
              .then(() => setCopied(true))
              .catch(() => setCopied(false))
          }
        >
          {copied ? "Copiée" : "Copier la clé"}
        </Button>
        <Button type="button" variant="ghost" onClick={onDone}>
          C&apos;est fait
        </Button>
      </div>
    </div>
  );
}

/**
 * The Windows program for the sites with a code (ADR-105): the person types the code of the
 * image, the program takes the files and sends them here. Where to get it, and its key.
 */
export function DceDeskCard() {
  const state = useAdminApi<AdminDceDeskKey>("/admin/dce-desk-key");
  const act = useAdminAction();
  const [key, setKey] = useState<string | null>(null);
  const [ask, question] = useQuestion();
  const has = Boolean(state.data?.created_at);

  async function create() {
    const made = await act.run(() =>
      api<{ key: string }>("/admin/dce-desk-key", { method: "POST" }),
    );
    if (!made) return;
    setKey(made.key);
    state.reload();
  }

  return (
    <Card title="Programme pour Windows" color="sky" id="programme">
      <div className="space-y-4">
        <p className="text-sm text-slate-700">
          Pour les sites qui demandent un code : vous tapez le code, le
          programme fait le reste.
        </p>
        <ol className="list-decimal space-y-1 pl-5 text-sm text-slate-700">
          {STEPS.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
        {(act.error || state.error) && (
          <Alert tone="danger">{act.error ?? state.error}</Alert>
        )}
        {key && <NewKey value={key} onDone={() => setKey(null)} />}
        <div className="flex flex-wrap items-center gap-3">
          <a
            className="inline-flex items-center justify-center rounded-md bg-brand-navy px-3.5 py-2 text-sm font-semibold text-white hover:bg-[#0a2a63] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-navy"
            href={DESK_PROGRAM_URL}
          >
            Télécharger le programme
          </a>
          {state.data && (
            <Button
              type="button"
              variant="secondary"
              busy={act.busy}
              onClick={() =>
                has
                  ? ask({
                      title: "Créer une nouvelle clé ?",
                      confirmLabel: "Créer la clé",
                      danger: false,
                      text: "L'ancienne clé ne marchera plus : il faudra coller la nouvelle dans le programme.",
                      onConfirm: create,
                    })
                  : void create()
              }
            >
              {has ? "Créer une nouvelle clé" : "Créer la clé"}
            </Button>
          )}
          {has && (
            <Button
              type="button"
              variant="ghost"
              disabled={act.busy}
              onClick={() =>
                ask({
                  title: "Fermer la clé ?",
                  confirmLabel: "Fermer la clé",
                  text: "Le programme ne pourra plus rien envoyer. Les DCE déjà envoyés restent.",
                  onConfirm: async () => {
                    await apiDone("/admin/dce-desk-key", { method: "DELETE" });
                    setKey(null);
                    state.reload();
                  },
                })
              }
            >
              Fermer la clé
            </Button>
          )}
        </div>
        {state.data && (
          <p className="text-xs text-slate-600">{deskKeyLine(state.data)}</p>
        )}
      </div>
      {question}
    </Card>
  );
}
