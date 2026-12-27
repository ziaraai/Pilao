"use client";

import { useState } from "react";

import { ConfirmWindow } from "@/components/crm/invoice-actions";
import { PreparedLines } from "@/components/requests/prepared-lines";
import { Alert, Button, Card, Field, Input, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { addedFromRows, addedTotal, linesProblem } from "@/lib/consultation";
import { formatCents } from "@/lib/format";
import { rowsFromPrepared } from "@/lib/requests";
import type { CompanyRequest } from "@/lib/types";

/** The quote Pilao prepared with the company's own prices: read again, changed, then sent. */
export function Answer({
  request,
  onDone,
}: {
  request: CompanyRequest;
  onDone: (next: CompanyRequest) => void;
}) {
  const [rows, setRows] = useState(() => rowsFromPrepared(request.lines));
  const [startsOn, setStartsOn] = useState(
    request.starts_on ?? request.need.starts_on ?? "",
  );
  const [message, setMessage] = useState(request.message ?? "");
  const [asking, setAsking] = useState<"send" | "decline" | null>(null);
  const [checked, setChecked] = useState(false);
  const total = addedTotal(rows);
  const vat = Math.round((total * request.vat_bp) / 10_000);
  const unpriced = rows.filter((r) => r.label.trim() && !r.price.trim());

  const problem =
    linesProblem(rows) ??
    (startsOn ? null : "Dites quand vous pouvez commencer.");

  function onSend() {
    setChecked(true);
    if (!problem) setAsking("send");
  }

  return (
    <Card title="Votre devis, déjà préparé" color="green">
      <div className="space-y-5">
        <p className="text-sm text-slate-600">
          Chaque prix vient de chez vous : sa source est écrite dessous. Changez
          ce que vous voulez.
        </p>
        <PreparedLines rows={rows} onChange={setRows} checked={checked} />
        <dl className="ml-auto grid max-w-xs grid-cols-2 gap-1 text-sm">
          <dt className="text-slate-600">Total HT</dt>
          <dd className="text-right tabular-nums">{formatCents(total)}</dd>
          <dt className="text-slate-600">
            TVA {(request.vat_bp / 100).toLocaleString("fr-FR")} %
          </dt>
          <dd className="text-right tabular-nums">{formatCents(vat)}</dd>
          <dt className="font-semibold">Total TTC</dt>
          <dd className="text-right text-lg font-bold tabular-nums">
            {formatCents(total + vat)}
          </dd>
        </dl>
        <div className="grid gap-4 @2xl/page:grid-cols-[14rem_minmax(0,1fr)]">
          <Field
            label="Vous pouvez commencer le"
            htmlFor="answer-start"
            hint="Le client compare aussi les dates."
          >
            <Input
              id="answer-start"
              type="date"
              value={startsOn}
              onChange={(e) => setStartsOn(e.target.value)}
            />
          </Field>
          <Field label="Un mot au client (facultatif)" htmlFor="answer-message">
            <Textarea
              id="answer-message"
              rows={3}
              maxLength={1000}
              placeholder="ex. Nous entretenons déjà deux écoles à côté."
              value={message}
              onChange={(e) => setMessage(e.target.value)}
            />
          </Field>
        </div>
        {checked && problem && <Alert tone="danger">{problem}</Alert>}
        <div className="flex flex-wrap items-center gap-3">
          <Button type="button" onClick={onSend}>
            Valider et envoyer
          </Button>
          <Button
            type="button"
            variant="ghost"
            onClick={() => setAsking("decline")}
          >
            Ne pas répondre
          </Button>
          <p role="status" className="text-sm text-slate-600">
            {unpriced.length
              ? `Donnez le prix : ${unpriced.map((r) => r.label).join(", ")}.`
              : startsOn
                ? "Prêt à partir."
                : "Dites quand vous pouvez commencer."}
          </p>
        </div>
      </div>
      {asking === "send" && (
        <ConfirmWindow
          id="answer-send"
          title="Envoyer ce devis au client ?"
          confirmLabel="Envoyer le devis"
          onClose={() => setAsking(null)}
          onConfirm={async () =>
            onDone(
              await api<CompanyRequest>(`/crm/requests/${request.id}/send`, {
                json: {
                  lines: addedFromRows(rows),
                  starts_on: startsOn,
                  message: message.trim(),
                },
              }),
            )
          }
        >
          <p>
            {request.client_name} reçoit votre devis de {formatCents(total)} HT.
            Il prend votre prochain numéro et entre dans vos devis.
          </p>
          <p>Le client peut l&apos;accepter et le signer en ligne.</p>
        </ConfirmWindow>
      )}
      {asking === "decline" && (
        <ConfirmWindow
          id="answer-decline"
          title="Laisser cette demande ?"
          confirmLabel="Ne pas répondre"
          onClose={() => setAsking(null)}
          onConfirm={async () =>
            onDone(
              await api<CompanyRequest>(`/crm/requests/${request.id}/decline`, {
                method: "POST",
              }),
            )
          }
        >
          <p>
            Elle va à une autre entreprise. Cela ne change rien aux prochaines
            demandes que vous recevrez.
          </p>
        </ConfirmWindow>
      )}
    </Card>
  );
}
