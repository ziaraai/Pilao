"use client";

import { useState } from "react";

import { AdminTitle, CELL, HEAD, Loaded, NUM } from "@/components/admin/ui";
import { useQuestion } from "@/components/dialog";
import {
  Alert,
  Badge,
  Button,
  Card,
  tableHead,
  tableRow,
} from "@/components/ui";
import { useAdminAction, useAdminApi } from "@/lib/admin-auth";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { Tone } from "@/lib/labels";
import { OFFER_STATUS } from "@/lib/requests";
import type { AdminRequest, AdminRequests } from "@/lib/types";

const STATUS: Record<AdminRequest["status"], { label: string; tone: Tone }> = {
  reading: { label: "Lecture", tone: "neutral" },
  draft: { label: "Pas envoyée", tone: "neutral" },
  open: { label: "Ouverte", tone: "info" },
  chosen: { label: "Devis accepté", tone: "ok" },
  closed: { label: "Terminée", tone: "neutral" },
};

/** « Demandes de clients » (ADR-095): the page opened or not, each request and where it went.
 * Never the client's name, phone or e-mail. */
export default function AdminRequestsPage() {
  const data = useAdminApi<AdminRequests>("/admin/requests");
  const [ask, question] = useQuestion();
  const action = useAdminAction();
  const [copied, setCopied] = useState(false);

  async function change(fn: () => Promise<AdminRequests>) {
    const next = await action.run(fn);
    if (next) data.setData(next);
  }

  return (
    <div className="space-y-6">
      <AdminTitle
        title="Demandes de clients"
        subtitle="Un client décrit son besoin, les entreprises qui conviennent répondent avec un devis préparé à leurs prix, le client les compare et choisit."
        readOnly={false}
      />
      {action.error && <Alert tone="danger">{action.error}</Alert>}
      <Loaded state={data}>
        {(d) => (
          <>
            <Card title="La page des clients" color="sky">
              <div className="space-y-3 text-sm">
                <Switch
                  label="Ouverte à tout le monde"
                  hint="Fermée, seule l'adresse d'essai ci-dessous fonctionne. Avant de l'ouvrir : l'avis d'un juriste."
                  checked={d.open}
                  disabled={action.busy}
                  onChange={(open) =>
                    change(() =>
                      api("/admin/requests/settings", {
                        method: "PUT",
                        json: { open, individuals: d.individuals },
                      }),
                    )
                  }
                />
                <Switch
                  label="Ouverte aussi aux particuliers"
                  hint="Un particulier a 14 jours pour changer d'avis : à ouvrir après l'avis d'un juriste."
                  checked={d.individuals}
                  disabled={action.busy}
                  onChange={(individuals) =>
                    change(() =>
                      api("/admin/requests/settings", {
                        method: "PUT",
                        json: { open: d.open, individuals },
                      }),
                    )
                  }
                />
                <div className="flex flex-wrap items-center gap-3 border-t border-slate-200 pt-3">
                  <p className="min-w-0 flex-1">
                    Adresse d&apos;essai :{" "}
                    <a
                      href={d.trial_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="font-semibold text-brand-navy underline [overflow-wrap:anywhere]"
                    >
                      {d.trial_url}
                    </a>
                  </p>
                  <Button
                    variant="secondary"
                    onClick={async () => {
                      await navigator.clipboard.writeText(d.trial_url);
                      setCopied(true);
                    }}
                  >
                    {copied ? "Copiée" : "Copier"}
                  </Button>
                </div>
                <p className="text-slate-600">
                  {d.companies === 0
                    ? "Aucune entreprise n'a le module « Demandes de clients » : activez-le dans Entreprises."
                    : `${d.companies} entreprise${d.companies > 1 ? "s reçoivent" : " reçoit"} les demandes.`}
                  {d.drafts > 0 &&
                    ` ${d.drafts} demande${d.drafts > 1 ? "s" : ""} écrite${d.drafts > 1 ? "s" : ""} mais pas envoyée${d.drafts > 1 ? "s" : ""}.`}
                </p>
              </div>
            </Card>
            <Card
              title={`Demandes envoyées (${d.items.length})`}
              color="blue"
              flush
            >
              {d.items.length === 0 ? (
                <p className="px-5 py-4 text-sm text-slate-600">
                  Aucune demande envoyée.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className={tableHead}>
                        <th className={HEAD}>Demande</th>
                        <th className={HEAD}>Reçue le</th>
                        <th className={HEAD}>État</th>
                        <th className={HEAD}>Entreprises</th>
                        <th className={`${NUM} font-semibold`}>Devis</th>
                        <th className={HEAD}>
                          <span className="sr-only">Action</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {d.items.map((r) => (
                        <tr key={r.id} className={`${tableRow} align-top`}>
                          <td className={CELL}>
                            <span className="font-medium">{r.title}</span>
                            <span className="block text-xs text-slate-600">
                              {[r.trade, r.city].filter(Boolean).join(", ")}
                            </span>
                            {r.trial && <Badge tone="neutral">Essai</Badge>}
                          </td>
                          <td className={`${CELL} whitespace-nowrap`}>
                            {formatDate(r.opened_at)}
                          </td>
                          <td className={`${CELL} whitespace-nowrap`}>
                            <Badge tone={STATUS[r.status].tone}>
                              {STATUS[r.status].label}
                            </Badge>
                          </td>
                          <td className={CELL}>
                            {r.companies.length === 0
                              ? "Aucune"
                              : r.companies.map((c, i) => (
                                  <span key={i} className="block">
                                    {c.name}{" "}
                                    <span className="text-xs text-slate-600">
                                      (
                                      {OFFER_STATUS[
                                        c.status
                                      ].label.toLowerCase()}
                                      )
                                    </span>
                                  </span>
                                ))}
                          </td>
                          <td className={NUM}>{r.quotes}</td>
                          <td className={CELL}>
                            {r.status === "open" && (
                              <Button
                                variant="ghost"
                                disabled={action.busy}
                                aria-label={`Arrêter la demande ${r.title}`}
                                onClick={() =>
                                  ask({
                                    title: `Arrêter « ${r.title} » ?`,
                                    confirmLabel: "Arrêter la demande",
                                    text: "Le client et les entreprises ne pourront plus rien en faire.",
                                    onConfirm: () =>
                                      change(() =>
                                        api(`/admin/requests/${r.id}/stop`, {
                                          method: "POST",
                                        }),
                                      ),
                                  })
                                }
                              >
                                Arrêter
                              </Button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </>
        )}
      </Loaded>
      {question}
    </div>
  );
}

function Switch({
  label,
  hint,
  checked,
  disabled,
  onChange,
}: {
  label: string;
  hint: string;
  checked: boolean;
  disabled: boolean;
  onChange: (on: boolean) => void;
}) {
  return (
    <label className="flex items-start gap-3">
      <input
        type="checkbox"
        className="mt-0.5 size-5"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>
        <span className="font-semibold">{label}</span>
        <span className="block text-xs text-slate-600">{hint}</span>
      </span>
    </label>
  );
}
