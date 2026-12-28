"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { ConfirmWindow } from "@/components/crm/invoice-actions";
import { OrderMailWindow } from "@/components/crm/mail-window";
import {
  CorrectReceivedForm,
  ExpectedText,
  OrderStateBadge,
  ReceiveWindow,
} from "@/components/crm/order-actions";
import { OrderEditor } from "@/components/crm/order-editor";
import {
  Alert,
  Button,
  Card,
  Field,
  Input,
  Loading,
  PageTitle,
  tableHead,
  tableRow,
  Textarea,
} from "@/components/ui";
import { api } from "@/lib/api";
import { parisToday } from "@/lib/crm-execution";
import { formatCents, formatDate, formatDateTimeShort } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { leftToReceive, quantityText } from "@/lib/logistics";
import type { CrmOrder } from "@/lib/types";
import { useMadeFile } from "@/lib/use-made-file";

type Win = "mail" | "receive" | "receive-all" | "close" | "cancel" | "other";

const LINE_GRID =
  "@2xl/page:grid-cols-3 @[58rem]/page:grid-cols-[7rem_minmax(0,1fr)_7rem_7rem_7rem_7rem_minmax(0,8rem)]";

export default function OrderPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const order = useApi<CrmOrder>(
    `/crm/orders/${id}`,
    (o) => o.file_status === "making",
  );

  if (order.error && !order.data)
    return <Alert tone="danger">{order.error}</Alert>;
  const o = order.data;
  if (!o) return <Loading />;
  const updated = (next: CrmOrder) => {
    order.setData(next);
    order.reload();
  };

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <Link href="/crm/commandes" className="text-sm text-brand-navy underline">
        ← Commandes
      </Link>
      {o.status === "draft" ? (
        <>
          <PageTitle
            title={`Brouillon de commande — ${o.supplier.name}`}
            subtitle="Rien ne part au fournisseur : passez la commande, puis envoyez-la sur votre clic."
            icon="orders"
            color="green"
          />
          <Card color="green">
            <OrderEditor
              order={o}
              onSaved={updated}
              onDeleted={() => router.push("/crm/commandes")}
            />
          </Card>
        </>
      ) : (
        <Placed order={o} onChange={updated} />
      )}
    </div>
  );
}

function Placed({
  order: o,
  onChange,
}: {
  order: CrmOrder;
  onChange: (o: CrmOrder) => void;
}) {
  const [win, setWin] = useState<Win | null>(null);
  const [correcting, setCorrecting] = useState<string | null>(null);
  const [editingTerms, setEditingTerms] = useState(false);
  const act = useAction();
  const download = useMadeFile(`/crm/orders/${o.id}/download`);
  const today = parisToday();
  const open = o.status === "ordered" || o.status === "partial";
  const anyReceived = o.lines.some((l) => Number(l.received_qty) > 0);
  const close = () => setWin(null);

  async function post(path: string) {
    const res = await act.run(() =>
      api<CrmOrder>(`/crm/orders/${o.id}/${path}`, { method: "POST" }),
    );
    if (res) onChange(res);
    return res;
  }
  return (
    <>
      <PageTitle
        title={`Commande ${o.number ?? ""}`}
        subtitle={`${o.supplier.name} · ${o.destination === "depot" ? "livrée au dépôt" : `livrée sur le chantier « ${o.project?.title ?? ""} »`}`}
        icon="orders"
        color="green"
        actions={<OrderStateBadge order={o} />}
      />
      {(act.error || download.error) && (
        <Alert tone="danger">{act.error ?? download.error}</Alert>
      )}

      <Card color="green">
        <dl className="grid gap-4 text-sm sm:grid-cols-2 @2xl/page:grid-cols-3 @[58rem]/page:grid-cols-5">
          <div>
            <dt className="text-slate-600">Commandée le</dt>
            <dd className="font-semibold">
              {o.ordered_on ? formatDate(o.ordered_on) : "—"}
            </dd>
          </div>
          <div>
            <dt className="text-slate-600">Attendue</dt>
            <dd className="font-semibold">
              {o.expected_on ? formatDate(o.expected_on) : "—"}{" "}
              <ExpectedText order={o} today={today} />
            </dd>
          </div>
          <div>
            <dt className="text-slate-600">Lignes reçues</dt>
            <dd className="font-semibold">
              {o.lines_received} sur {o.lines.length}
            </dd>
          </div>
          <div>
            <dt className="text-slate-600">Total HT</dt>
            <dd className="font-semibold">{formatCents(o.total_ht_cents)}</dd>
          </div>
          <div>
            <dt className="text-slate-600">Envoi</dt>
            <dd className="font-semibold">
              {o.sent_at
                ? o.sent_how === "email"
                  ? `par e-mail le ${formatDateTimeShort(o.sent_at)}${o.sent_to ? ` à ${o.sent_to}` : ""}`
                  : `commandée autrement le ${formatDateTimeShort(o.sent_at)}`
                : "pas encore envoyée"}
            </dd>
          </div>
        </dl>
        {o.delivery_address && (
          <p className="mt-3 text-sm text-slate-700">
            Livraison : {o.delivery_address}
          </p>
        )}
        {o.note && (
          <p className="mt-1 text-sm text-slate-700">Note : {o.note}</p>
        )}
      </Card>

      {o.file_status === "making" && (
        <Alert tone="info">Le bon de commande se prépare…</Alert>
      )}
      {o.file_status === "error" && (
        <Alert tone="danger">
          Le bon de commande n&apos;a pas pu être fait
          {o.file_error ? ` (${o.file_error})` : ""}.{" "}
          <Button variant="ghost" onClick={() => post("file")} busy={act.busy}>
            Refaire le bon de commande
          </Button>
        </Alert>
      )}

      <div className="flex flex-wrap gap-2">
        {o.status !== "cancelled" && !o.sent_at && (
          <>
            <Button
              onClick={() => setWin("mail")}
              disabled={o.file_status !== "ready"}
            >
              Envoyer par e-mail
            </Button>
            <Button variant="secondary" onClick={() => setWin("other")}>
              Commandée autrement
            </Button>
          </>
        )}
        {open && (
          <>
            <Button variant="secondary" onClick={() => setWin("receive-all")}>
              Tout reçu
            </Button>
            <Button variant="secondary" onClick={() => setWin("receive")}>
              Réception
            </Button>
          </>
        )}
        {o.status === "partial" && (
          <Button variant="ghost" onClick={() => setWin("close")}>
            Clore
          </Button>
        )}
        {open && !anyReceived && (
          <Button variant="ghost" onClick={() => setWin("cancel")}>
            Annuler la commande
          </Button>
        )}
        {o.file_status === "ready" && (
          <>
            <Button
              variant="secondary"
              onClick={() => download.see()}
              busy={download.busy}
            >
              Voir le bon
            </Button>
            <Button
              variant="ghost"
              onClick={() => download.save()}
              busy={download.busy}
            >
              Télécharger le PDF
            </Button>
            <Button
              variant="ghost"
              onClick={() => download.save({ format: "docx" })}
              busy={download.busy}
            >
              Télécharger le Word
            </Button>
          </>
        )}
        {open && (
          <Button
            variant="ghost"
            aria-expanded={editingTerms}
            onClick={() => setEditingTerms((v) => !v)}
          >
            Date souhaitée et note
          </Button>
        )}
      </div>

      {editingTerms && (
        <Terms
          order={o}
          onDone={(next) => {
            setEditingTerms(false);
            onChange(next);
          }}
          onCancel={() => setEditingTerms(false)}
        />
      )}

      <Card title={`Lignes (${o.lines.length})`} color="green" flush>
        <div
          aria-hidden="true"
          className={`hidden gap-x-4 px-5 py-2 @[58rem]/page:grid ${LINE_GRID} ${tableHead}`}
        >
          <span>Référence</span>
          <span>Désignation</span>
          <span className="text-right">Quantité</span>
          <span className="text-right">Reçu</span>
          <span className="text-right">Prix HT</span>
          <span className="text-right">Total HT</span>
          <span />
        </div>
        <ul>
          {o.lines.map((l) => {
            const left = leftToReceive(l);
            return (
              <li key={l.id} className={tableRow}>
                <div
                  className={`grid gap-x-4 gap-y-1 px-5 py-3 @[58rem]/page:items-center ${LINE_GRID}`}
                >
                  <span className="text-sm text-slate-700">
                    {l.supplier_ref ?? "—"}
                  </span>
                  <span className="text-sm font-semibold text-slate-900">
                    {l.label}
                    {l.product_id == null && (
                      <span className="font-normal text-slate-600">
                        {" "}
                        (ligne libre)
                      </span>
                    )}
                  </span>
                  <span className="text-sm @[58rem]/page:text-right">
                    {quantityText(l.quantity, l.unit)}
                  </span>
                  <span
                    className={`text-sm @[58rem]/page:text-right ${Number(left) > 0 ? "text-slate-700" : "font-semibold text-green-800"}`}
                  >
                    <span className="@[58rem]/page:hidden">Reçu : </span>
                    {quantityText(l.received_qty, l.unit)}
                  </span>
                  <span className="text-sm @[58rem]/page:text-right">
                    {formatCents(l.unit_cost_cents)}
                  </span>
                  <span className="text-sm font-semibold @[58rem]/page:text-right">
                    {formatCents(l.total_cents)}
                  </span>
                  <span className="@[58rem]/page:text-right">
                    {o.status !== "cancelled" && Number(l.received_qty) > 0 && (
                      <Button
                        variant="ghost"
                        aria-expanded={correcting === l.id}
                        onClick={() =>
                          setCorrecting((c) => (c === l.id ? null : l.id))
                        }
                      >
                        Corriger
                      </Button>
                    )}
                  </span>
                </div>
                {correcting === l.id && (
                  <div className="px-5 pb-4">
                    <CorrectReceivedForm
                      order={o}
                      line={l}
                      onDone={(next) => {
                        setCorrecting(null);
                        onChange(next);
                      }}
                      onCancel={() => setCorrecting(null)}
                    />
                  </div>
                )}
              </li>
            );
          })}
        </ul>
        <p className="border-t border-slate-200 px-5 py-3 text-right text-base font-bold">
          Total HT : {formatCents(o.total_ht_cents)}
        </p>
      </Card>

      {win === "mail" && (
        <OrderMailWindow order={o} onDone={onChange} onClose={close} />
      )}
      {(win === "receive" || win === "receive-all") && (
        <ReceiveWindow
          order={o}
          all={win === "receive-all"}
          onDone={onChange}
          onClose={close}
        />
      )}
      {win === "other" && (
        <ConfirmWindow
          id="order-other"
          title="Commandée autrement"
          confirmLabel="C'est commandé"
          onConfirm={() => post("ordered-other")}
          onClose={close}
        >
          <p>
            Vous avez commandé par téléphone ou sur le site du fournisseur :
            Pilao le note, sans rien envoyer.
          </p>
        </ConfirmWindow>
      )}
      {win === "close" && (
        <ConfirmWindow
          id="order-close"
          title="Clore la commande"
          confirmLabel="Clore"
          onConfirm={() => post("close")}
          onClose={close}
        >
          <p>
            Le reste ne viendra pas : la commande passe à « Livrée, reste non
            livré » et ne compte plus « en commande ».
          </p>
        </ConfirmWindow>
      )}
      {win === "cancel" && (
        <ConfirmWindow
          id="order-cancel"
          title="Annuler la commande"
          confirmLabel="Annuler la commande"
          danger
          onConfirm={() => post("cancel")}
          onClose={close}
        >
          <p>
            Rien n&apos;a été reçu. Si le fournisseur l&apos;a déjà, prévenez-le
            : Pilao n&apos;envoie rien.
          </p>
        </ConfirmWindow>
      )}
    </>
  );
}

function Terms({
  order,
  onDone,
  onCancel,
}: {
  order: CrmOrder;
  onDone: (o: CrmOrder) => void;
  onCancel: () => void;
}) {
  const [expected, setExpected] = useState(order.expected_on ?? "");
  const [note, setNote] = useState(order.note ?? "");
  const save = useAction();

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const res = await save.run(() =>
      api<CrmOrder>(`/crm/orders/${order.id}/terms`, {
        method: "PUT",
        json: { expected_on: expected || null, note },
      }),
    );
    if (res) onDone(res);
  }

  return (
    <Card color="green">
      <form onSubmit={submit} className="space-y-4">
        {save.error && <Alert tone="danger">{save.error}</Alert>}
        <div className="grid gap-4 @2xl/page:grid-cols-3">
          <Field label="Date souhaitée" htmlFor="terms-expected">
            <Input
              id="terms-expected"
              type="date"
              value={expected}
              onChange={(e) => setExpected(e.target.value)}
            />
          </Field>
          <div className="@2xl/page:col-span-2">
            <Field
              label="Note pour le fournisseur"
              htmlFor="terms-note"
              hint={
                order.sent_at
                  ? undefined
                  : "Le bon de commande est refait avec la nouvelle note."
              }
            >
              <Textarea
                id="terms-note"
                rows={2}
                maxLength={2000}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            </Field>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button type="submit" busy={save.busy}>
            Enregistrer
          </Button>
          <Button variant="ghost" type="button" onClick={onCancel}>
            Annuler
          </Button>
        </div>
      </form>
    </Card>
  );
}
