"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";

import {
  Alert,
  Badge,
  Button,
  Card,
  Empty,
  Field,
  Input,
  Loading,
  PageTitle,
  tableHead,
  tableRow,
} from "@/components/ui";
import { api } from "@/lib/api";
import { formatCents, formatDate } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { OFFER_STATUS, kmText, timeLeft } from "@/lib/requests";
import type {
  CompanyRequestItem,
  CompanyRequests,
  RequestSettings,
} from "@/lib/types";

const GRID =
  "@2xl/page:grid-cols-2 @4xl/page:grid-cols-[minmax(0,1fr)_minmax(0,14rem)_7rem_9rem_10rem]";

/** « Demandes »: what clients ask, already with a quote to read again (ADR-095). */
export default function CompanyRequestsPage() {
  const requests = useApi<CompanyRequests>("/crm/requests");
  const settings = useApi<RequestSettings>("/crm/requests/settings");
  const items = requests.data?.items ?? [];
  const waiting = items.filter((r) => r.status === "invited");
  const others = items.filter((r) => r.status !== "invited");

  return (
    <div className="space-y-4 @2xl/page:space-y-6">
      <PageTitle
        title="Demandes de clients"
        intro="Des clients décrivent leur besoin sur Pilao. Celles qui vous conviennent arrivent ici, avec un devis déjà préparé à vos prix. Rien ne part sans vous."
        icon="requests"
        color="green"
      />
      {settings.data && !settings.data.has_prices && (
        <Alert tone="warning">
          « Ma liste de prix » est vide : Pilao ne peut pas préparer vos prix.{" "}
          <Link href="/profil" className="font-semibold underline">
            La remplir dans le Profil
          </Link>
        </Alert>
      )}
      {settings.data?.paused && (
        <Alert tone="info">
          En pause : vous ne recevez plus de nouvelles demandes.
        </Alert>
      )}
      {requests.error && <Alert tone="danger">{requests.error}</Alert>}
      {!requests.data ? (
        !requests.error && <Loading />
      ) : items.length === 0 ? (
        <Empty>
          Aucune demande pour le moment. Vous recevez un e-mail dès qu&apos;un
          client près de chez vous cherche votre métier.
        </Empty>
      ) : (
        <>
          {waiting.length > 0 && (
            <List title={`À répondre (${waiting.length})`} items={waiting} />
          )}
          {others.length > 0 && (
            <List title={`Vos réponses (${others.length})`} items={others} />
          )}
        </>
      )}
      {settings.data && (
        <Settings
          key={`${settings.data.radius_km}${settings.data.paused}`}
          settings={settings.data}
          onSaved={settings.setData}
        />
      )}
    </div>
  );
}

function List({
  title,
  items,
}: {
  title: string;
  items: CompanyRequestItem[];
}) {
  const [now] = useState(() => new Date());
  return (
    <Card title={title} color="green" icon="requests" flush>
      <div
        aria-hidden="true"
        className={`hidden gap-x-4 px-5 py-2 @4xl/page:grid ${GRID} ${tableHead}`}
      >
        <span>Demande</span>
        <span>Lieu</span>
        <span>Reçue le</span>
        <span className="text-right">Votre devis HT</span>
        <span>État</span>
      </div>
      <ul>
        {items.map((r) => {
          const left = timeLeft(r.answer_by, now);
          return (
            <li
              key={r.id}
              className={`grid gap-x-4 gap-y-1 px-5 py-3 @4xl/page:items-center ${GRID} ${tableRow}`}
            >
              <Link
                href={`/crm/demandes/${r.id}`}
                className="font-semibold text-brand-navy underline"
              >
                {r.title}
              </Link>
              <span className="text-sm text-slate-700">
                {[r.city, kmText(r.km)].filter(Boolean).join(", ") || "—"}
              </span>
              <span className="text-sm text-slate-700">
                {formatDate(r.received_at)}
              </span>
              <span className="text-sm @4xl/page:text-right">
                {r.total_ht_cents === null
                  ? "—"
                  : formatCents(r.total_ht_cents)}
              </span>
              <span className="flex flex-wrap items-center gap-2">
                <Badge tone={OFFER_STATUS[r.status].tone}>
                  {OFFER_STATUS[r.status].label}
                </Badge>
                {r.status === "invited" && left && (
                  <span className="text-xs text-slate-600">reste {left}</span>
                )}
              </span>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

/** How far, and a pause: the company decides what reaches it. */
function Settings({
  settings,
  onSaved,
}: {
  settings: RequestSettings;
  onSaved: (next: RequestSettings) => void;
}) {
  const [radius, setRadius] = useState(String(settings.radius_km));
  const [problem, setProblem] = useState<string | null>(null);
  const action = useAction();

  async function save(change: { radius_km?: number; paused?: boolean }) {
    const next = await action.run(() =>
      api<RequestSettings>("/crm/requests/settings", {
        method: "PUT",
        json: {
          radius_km: settings.radius_km,
          paused: settings.paused,
          ...change,
        },
      }),
    );
    if (next) onSaved(next);
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const km = Number(radius);
    if (!Number.isInteger(km) || km < 1 || km > 300)
      return setProblem("Entre 1 et 300 km.");
    setProblem(null);
    void save({ radius_km: km });
  }

  return (
    <Card title="Ce que vous recevez" color="slate">
      <p className="text-sm text-slate-700">
        {settings.trades.length
          ? `Vos métiers : ${settings.trades.join(", ").toLowerCase()}. `
          : "Aucun métier choisi : vous ne recevez rien. "}
        {settings.town
          ? `Autour de ${settings.town}. `
          : "Votre adresse n'est pas complète : la distance n'est pas connue. "}
        <Link href="/profil" className="font-semibold underline">
          Modifier dans le Profil
        </Link>
      </p>
      <form
        onSubmit={onSubmit}
        noValidate
        className="mt-4 flex flex-wrap items-end gap-3"
      >
        <div className="w-44">
          <Field label="Jusqu'à (km)" htmlFor="requests-radius" error={problem}>
            <Input
              id="requests-radius"
              inputMode="numeric"
              maxLength={3}
              value={radius}
              onChange={(e) => setRadius(e.target.value.replace(/\D/g, ""))}
            />
          </Field>
        </div>
        <Button type="submit" variant="secondary" busy={action.busy}>
          Enregistrer
        </Button>
        <Button
          type="button"
          variant="ghost"
          disabled={action.busy}
          onClick={() => save({ paused: !settings.paused })}
        >
          {settings.paused
            ? "Recevoir à nouveau des demandes"
            : "Mettre en pause"}
        </Button>
      </form>
      {action.error && (
        <div className="mt-3">
          <Alert tone="danger">{action.error}</Alert>
        </div>
      )}
    </Card>
  );
}
