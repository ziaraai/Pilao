"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense } from "react";

import { Answer } from "@/components/requests/answer";
import {
  Alert,
  Badge,
  Button,
  Card,
  Loading,
  PageTitle,
} from "@/components/ui";
import { api } from "@/lib/api";
import { formatCents, formatDate, formatDateTimeShort } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import {
  KINDS,
  OFFER_STATUS,
  kmText,
  needRows,
  ordinal,
  timeLeft,
} from "@/lib/requests";
import type { CompanyRequest, RequestFile } from "@/lib/types";

export default function CompanyRequestPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Request />
    </Suspense>
  );
}

function Request() {
  const { id } = useParams<{ id: string }>();
  const { data, error, reload, setData } = useApi<CompanyRequest>(
    `/crm/requests/${id}`,
    // Pilao still prepares the quote, or its PDF is being made
    (r) => (r.status === "invited" && !r.prepared) || r.status === "sending",
  );
  if (!data)
    return error ? (
      <div className="space-y-3">
        <Alert tone="danger">{error}</Alert>
        <Button variant="secondary" onClick={reload}>
          Réessayer
        </Button>
      </div>
    ) : (
      <Loading />
    );

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <Link
        href="/crm/demandes"
        className="inline-block text-sm font-semibold text-brand-navy underline"
      >
        ← Demandes de clients
      </Link>
      <PageTitle
        title={data.title}
        subtitle={[
          data.client_name,
          KINDS.find((k) => k.key === data.kind)?.said,
          kmText(data.km),
        ]
          .filter(Boolean)
          .join(", ")}
        icon="requests"
        color="green"
      />
      <State request={data} />
      <div className="grid gap-6 @4xl/page:grid-cols-[minmax(0,1fr)_19rem] @4xl/page:items-start">
        <div className="min-w-0 space-y-6">
          {data.status === "invited" ? (
            data.prepared ? (
              <Answer
                key={data.id}
                request={data}
                onDone={(next) => {
                  setData(next);
                  reload(); // then read again until the quote has left
                }}
              />
            ) : (
              <Card title="Votre devis" color="green">
                <p role="status" className="text-sm text-slate-700">
                  Pilao prépare votre devis avec vos prix…
                </p>
              </Card>
            )
          ) : (
            <SentQuote request={data} />
          )}
        </div>
        <Need request={data} />
      </div>
    </div>
  );
}

/** Where the request stands, in one sentence. */
function State({ request: r }: { request: CompanyRequest }) {
  const left = timeLeft(r.answer_by, new Date());
  switch (r.status) {
    case "invited":
      return r.quote_error ? (
        <Alert tone="danger">{r.quote_error}</Alert>
      ) : (
        <Alert tone="warning">
          {left
            ? `Répondez avant le ${formatDateTimeShort(r.answer_by)} : il vous reste ${left}. Ensuite, votre place va à une autre entreprise.`
            : "Le délai est presque passé : répondez maintenant."}
        </Alert>
      );
    case "sending":
      return (
        <Alert tone="info">
          Le devis {r.quote_number} se prépare et part au client. Quelques
          secondes…
        </Alert>
      );
    case "sent":
      return (
        <Alert tone="ok">
          Votre devis {r.quote_number} est chez le client. Vous recevez un
          e-mail s&apos;il l&apos;accepte, le refuse ou vous pose une question.
        </Alert>
      );
    case "chosen":
      return (
        <Alert tone="ok">
          <strong>Le client a accepté votre devis.</strong> Ses coordonnées sont
          ci-dessous et dans votre annuaire : appelez-le.
        </Alert>
      );
    case "not_chosen":
      return (
        <Alert tone="info">
          Le client a choisi une autre entreprise. Votre devis est classé «
          Perdu ».
        </Alert>
      );
    case "refused":
      return <Alert tone="info">Le client a refusé votre devis.</Alert>;
    case "declined":
      return (
        <Alert tone="info">
          Vous avez laissé cette demande à une autre entreprise.
        </Alert>
      );
    case "expired":
      return (
        <Alert tone="info">
          Le délai de réponse est passé : la demande est allée à une autre
          entreprise.
        </Alert>
      );
    default:
      return <Alert tone="info">Le client a arrêté cette demande.</Alert>;
  }
}

/** Once answered: the quote, the client once chosen, one's places once lost. */
function SentQuote({ request: r }: { request: CompanyRequest }) {
  return (
    <>
      {r.contact && (
        <Card title="Votre client" color="green">
          <dl className="grid gap-x-4 gap-y-2 text-sm @xl/page:grid-cols-[8rem_minmax(0,1fr)]">
            {(
              [
                ["Nom", r.contact.name, null],
                ["Téléphone", r.contact.phone, "tel:"],
                ["E-mail", r.contact.email, "mailto:"],
                ["Adresse", r.contact.address, null],
              ] as const
            ).map(
              ([label, value, scheme]) =>
                value && (
                  <div key={label} className="contents">
                    <dt className="text-slate-600">{label}</dt>
                    <dd className="font-semibold [overflow-wrap:anywhere]">
                      {scheme ? (
                        <a
                          href={`${scheme}${value.replace(/\s/g, "")}`}
                          className="text-brand-navy underline"
                        >
                          {value}
                        </a>
                      ) : (
                        value
                      )}
                    </dd>
                  </div>
                ),
            )}
          </dl>
        </Card>
      )}
      {r.quote_id && (
        <Card
          title={`Votre devis ${r.quote_number ?? ""}`}
          color="green"
          actions={
            <Badge tone={OFFER_STATUS[r.status].tone}>
              {OFFER_STATUS[r.status].label}
            </Badge>
          }
        >
          {r.total_ht_cents !== null && (
            <p className="mb-3 text-2xl font-bold tabular-nums">
              {formatCents(r.total_ht_cents)}{" "}
              <span className="text-sm font-medium text-slate-600">HT</span>
            </p>
          )}
          <Link
            href={`/crm/devis/${r.quote_id}`}
            className="text-sm font-semibold text-brand-navy underline"
          >
            Ouvrir le devis
          </Link>
        </Card>
      )}
      {r.places && r.places.length > 0 && (
        <Card title="Votre place parmi les devis reçus" color="slate">
          <ul className="space-y-1 text-sm">
            {r.places.map((p) => (
              <li key={p.key} className="flex justify-between gap-4">
                <span>{p.label}</span>
                <span className="font-semibold">
                  {ordinal(p.place)} sur {p.among}
                </span>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-slate-600">
            Les noms et les prix des autres entreprises ne sont jamais montrés.
          </p>
        </Card>
      )}
    </>
  );
}

function Need({ request: r }: { request: CompanyRequest }) {
  return (
    <div className="min-w-0 space-y-6">
      <Card title="Ce que veut le client" color="slate">
        <dl className="space-y-3 text-sm">
          {needRows(r).map(({ label, value }) => (
            <div key={label}>
              <dt className="text-slate-600">{label}</dt>
              <dd className="whitespace-pre-line font-medium [overflow-wrap:anywhere]">
                {value}
              </dd>
            </div>
          ))}
        </dl>
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer font-semibold">Son texte</summary>
          <p className="mt-2 whitespace-pre-line text-slate-700 [overflow-wrap:anywhere]">
            {r.text}
          </p>
        </details>
        {r.files.length > 0 && (
          <ul className="mt-4 space-y-2 text-sm">
            {r.files.map((f) => (
              <li key={f.id}>
                <FileButton offer={r.id} file={f} />
              </li>
            ))}
          </ul>
        )}
      </Card>
      {r.reasons.length > 0 && (
        <Card title="Pourquoi vous" color="slate">
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {r.reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </Card>
      )}
      <p className="text-xs text-slate-600">
        Reçue le {formatDate(r.received_at)}.
        {["invited", "sending", "sent"].includes(r.status) &&
          " Le téléphone et l'e-mail du client vous sont donnés quand il accepte votre devis."}
      </p>
    </div>
  );
}

/** A client's photo or document: its address lasts a few minutes, asked on the tap. */
function FileButton({ offer, file }: { offer: string; file: RequestFile }) {
  const action = useAction();
  return (
    <>
      <button
        type="button"
        disabled={action.busy}
        className="text-left font-semibold text-brand-navy underline [overflow-wrap:anywhere] disabled:opacity-60"
        onClick={async () => {
          const link = await action.run(() =>
            api<{ url: string }>(`/crm/requests/${offer}/files/${file.id}`),
          );
          if (link) window.location.assign(link.url);
        }}
      >
        {file.name}
      </button>
      {action.error && <Alert tone="danger">{action.error}</Alert>}
    </>
  );
}
