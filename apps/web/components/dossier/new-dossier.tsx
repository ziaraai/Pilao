"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { OnItsWay } from "@/components/sending";
import { Alert, Button, Card, Field, Input } from "@/components/ui";
import { UploadButton } from "@/components/upload";
import { api } from "@/lib/api";
import { sendingLabel } from "@/lib/big-upload";
import { fromParisInput } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { Bid, BidKind } from "@/lib/types";
import { useSending } from "@/lib/use-sending";

/** « Nouveau dossier »: a public tender, or a company asking for a quote (ADR-052). */
export function NewDossier({ onClose }: { onClose?: () => void }) {
  const router = useRouter();
  const [kind, setKind] = useState<BidKind>("tender");
  const [form, setForm] = useState({ title: "", buyer_name: "", deadline: "" });
  const create = useAction();
  const upload = useAction();
  const { progress, send, cancel } = useSending();
  const consultation = kind === "consultation";

  /** « Nouvelle consultation » (25/11): the documents first; Pilao reads them and fills the
   * card (client, addresses, contact, reference) and finds the price file. */
  async function onDocuments(files: File[]) {
    const bid = await create.run(() =>
      api<Bid>("/bids", { json: { kind: "consultation" } }),
    );
    if (!bid) return;
    if (files.length) {
      // refused (too big, a virus…): the dossier's « Documents reçus » step takes them again
      await upload.run(() =>
        send({
          start: `/bids/${bid.id}/dce/uploads`,
          root: `/bids/${bid.id}/dce/uploads`,
          files,
          json: { mode: "new", analyse: true },
        }),
      );
    }
    router.push(`/dossiers/${bid.id}${files.length ? "?onglet=dce" : ""}`);
  }

  async function onCreate(e: React.FormEvent) {
    e.preventDefault();
    const bid = await create.run(() =>
      api<Bid>("/bids", {
        json: {
          kind,
          title: form.title,
          buyer_name: form.buyer_name || null,
          deadline_at: fromParisInput(form.deadline),
        },
      }),
    );
    if (bid) router.push(`/dossiers/${bid.id}`);
  }

  return (
    <Card
      id="nouveau"
      title="Nouveau dossier"
      color="blue"
      actions={
        onClose && (
          <Button type="button" variant="ghost" onClick={onClose}>
            Fermer
          </Button>
        )
      }
    >
      <fieldset className="mb-4">
        <legend className="text-sm font-medium text-slate-800">
          Type de dossier
        </legend>
        <div className="mt-1 flex flex-wrap gap-x-6 gap-y-2">
          {(
            [
              ["tender", "Appel d'offres public"],
              ["consultation", "Consultation d'une entreprise (devis)"],
            ] as [BidKind, string][]
          ).map(([value, label]) => (
            <label key={value} className="flex items-center gap-2 text-sm">
              <input
                type="radio"
                name="bid-kind"
                value={value}
                checked={kind === value}
                onChange={() => setKind(value)}
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>
      {consultation ? (
        <div className="space-y-3">
          <UploadButton
            id="consultation-upload"
            label="Créer et lire les documents"
            title="Glissez ici les documents reçus du client"
            hint="Fiche d'intervention, DPGF, bordereau, CCTP, plans… en PDF, Word, Excel, images ou ZIP. Pilao remplit la fiche (client, adresses, contact, référence) et trouve le fichier de prix."
            accept=".zip,.pdf,.docx,.doc,.odt,.rtf,.xlsx,.xls,.ods,.png,.jpg,.jpeg"
            multiple
            busy={create.busy || upload.busy}
            onFiles={onDocuments}
          />
          {progress && (
            <OnItsWay progress={progress} onCancel={cancel}>
              Envoi : <span aria-hidden>{sendingLabel(progress)}</span>. Ne
              fermez pas cette page.
            </OnItsWay>
          )}
          <p className="text-xs text-slate-500">
            La lecture des documents coûte le prix de la lecture d&apos;un
            fichier de prix, et la comprend. Rien n&apos;est inventé : ce que
            les documents ne disent pas reste à compléter.{" "}
            <button
              type="button"
              className="text-brand-navy underline"
              disabled={create.busy || upload.busy}
              onClick={() => onDocuments([])}
            >
              Créer sans documents
            </button>
          </p>
        </div>
      ) : (
        <>
          <form
            onSubmit={onCreate}
            className="grid items-end gap-3 sm:grid-cols-[2fr_1.5fr_1fr_auto]"
            noValidate
          >
            <Field label="Intitulé" htmlFor="bid-title">
              <Input
                id="bid-title"
                value={form.title}
                onChange={(e) => setForm({ ...form, title: e.target.value })}
                placeholder="ex. Nettoyage des écoles de Lyon"
              />
            </Field>
            <Field label="Acheteur" htmlFor="bid-buyer">
              <Input
                id="bid-buyer"
                value={form.buyer_name}
                onChange={(e) =>
                  setForm({ ...form, buyer_name: e.target.value })
                }
              />
            </Field>
            <Field label="Date limite (heure de Paris)" htmlFor="bid-deadline">
              <Input
                id="bid-deadline"
                type="datetime-local"
                value={form.deadline}
                onChange={(e) => setForm({ ...form, deadline: e.target.value })}
              />
            </Field>
            <Button type="submit" busy={create.busy}>
              Créer
            </Button>
          </form>
          <p className="mt-2 text-xs text-slate-500">
            L&apos;acheteur et la date limite seront repris du DCE s&apos;ils
            sont laissés vides.
          </p>
        </>
      )}
      {create.error && (
        <div className="mt-3">
          <Alert tone="danger">{create.error}</Alert>
        </div>
      )}
    </Card>
  );
}
