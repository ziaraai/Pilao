"use client";

import { useState } from "react";

import { Balance } from "@/components/admin/balances";
import {
  choiceOf,
  LiveVoices,
  type LiveChoice,
} from "@/components/admin/live-voices";
import { Alert, Button, Card, Field, Input } from "@/components/ui";
import { useAdminAction } from "@/lib/admin-auth";
import { api } from "@/lib/api";
import { formatDateTimeShort } from "@/lib/format";
import { lastLive, liveSummary } from "@/lib/settings";
import type { AdminLive, AdminLiveTest } from "@/lib/types";

type Run = (fn: () => Promise<unknown>) => Promise<boolean>;

/** The conversation in real time (ADR-073): the operator's ElevenLabs key, a trial that really
 * goes there and back, then the switch. */
export function LiveCard({
  live,
  run,
  onChanged,
}: {
  live: AdminLive;
  run: Run;
  onChanged: () => void;
}) {
  const [typed, setTyped] = useState("");
  const [code, setCode] = useState("");
  const [noTraining, setNoTraining] = useState(false);
  const [wanted, setWanted] = useState<LiveChoice | null>(null); // not tried yet
  const [result, setResult] = useState<AdminLiveTest | null>(null);
  const save = useAdminAction();
  const trial = useAdminAction();
  const hasKey = live.key_source !== "none";
  const tried = live.tried_at !== null;

  return (
    <Card title="Conversation en temps réel" color="sky" id="temps-reel">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <p className="text-sm font-semibold text-brand-navy">
              {liveSummary(live)}
            </p>
            <p className="text-xs text-slate-600">
              On parle à Pilao comme au téléphone, et on peut lui couper la
              parole. ElevenLabs écoute et parle, Pilao répond. Environ{" "}
              {perMinute(live.eur_per_minute)} la minute, payés sur votre compte
              ElevenLabs. Si elle ne s&apos;ouvre pas, la voix de
              l&apos;assistant (ci-dessus) prend la suite.
            </p>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4"
              checked={live.enabled}
              disabled={!hasKey || (!tried && !live.enabled)}
              aria-label="Conversation en temps réel active"
              onChange={(e) =>
                run(() =>
                  api("/admin/settings/live", {
                    method: "PUT",
                    json: { enabled: e.target.checked },
                  }),
                )
              }
            />
            Active
          </label>
        </div>
        {hasKey && <Balance key={live.key_last4} service="elevenlabs" />}
        {live.outdated && (
          <Alert tone="warning">
            Les réglages de la conversation ont changé avec la dernière version
            de Pilao. Essayez-la à nouveau pour les appliquer.
          </Alert>
        )}
        <form
          className="space-y-3"
          onSubmit={async (e) => {
            e.preventDefault();
            setResult(null);
            const done = await save.run(() =>
              api("/admin/settings/live/key", {
                method: "PUT",
                json: { key: typed, code },
              }),
            );
            if (done) {
              setTyped("");
              setCode("");
              setNoTraining(false);
              onChanged();
            }
          }}
        >
          <div className="flex flex-wrap gap-3">
            <div className="min-w-0 flex-1 basis-64">
              <Field
                label={
                  hasKey ? "Remplacer la clé ElevenLabs" : "Clé ElevenLabs"
                }
                htmlFor="live-key"
                hint={
                  hasKey
                    ? `Clé enregistrée : •••• ${live.key_last4}`
                    : "Sur elevenlabs.io, compte ouvert avec l'e-mail de l'entreprise : « Developers », « API Keys », une clé avec l'accès aux agents et aux voix, et « User » en lecture pour voir votre solde."
                }
              >
                <Input
                  id="live-key"
                  type="password"
                  autoComplete="off"
                  placeholder="sk_…"
                  value={typed}
                  onChange={(e) => setTyped(e.target.value)}
                />
              </Field>
            </div>
            <div className="w-full sm:w-80">
              <Field
                label="Code de l'application d'authentification"
                htmlFor="live-key-code"
                hint="Demandé à nouveau : ce compte entend les conversations."
              >
                <Input
                  id="live-key-code"
                  autoComplete="one-time-code"
                  autoCapitalize="none"
                  spellCheck={false}
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                />
              </Field>
            </div>
          </div>
          <label className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 shrink-0"
              checked={noTraining}
              onChange={(e) => setNoTraining(e.target.checked)}
            />
            <span>
              J&apos;ai coupé l&apos;entraînement dans ce compte ElevenLabs («
              Terms and Privacy », « Data use », « Improve the models for
              everyone »). Notre page « Confidentialité » le promet aux clients.
            </span>
          </label>
          <Button
            type="submit"
            variant={hasKey ? "secondary" : "primary"}
            busy={save.busy}
            disabled={!typed.trim() || !code.trim() || !noTraining}
          >
            Vérifier et enregistrer
          </Button>
        </form>
        {save.error && <Alert tone="danger">{save.error}</Alert>}
        {hasKey && (
          <LiveVoices
            live={live}
            choice={wanted ?? choiceOf(live)}
            onChange={(choice) => {
              setResult(null);
              setWanted(choice);
            }}
          />
        )}
        {wanted && (
          <p role="status" className="text-sm text-amber-900">
            Essayez la conversation pour garder ces réglages. En attendant, rien
            ne change pour vos clients.
          </p>
        )}
        {live.last && (
          <p
            className={`text-xs ${live.last.ok ? "text-slate-600" : "text-red-700"}`}
          >
            {lastLive(live.last)}
          </p>
        )}
        {tried && (
          <p className="text-xs text-slate-600">
            Dernier essai réussi le {formatDateTimeShort(live.tried_at)} — voix
            : {live.voice}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          <Button
            variant={
              hasKey && (!tried || live.outdated || wanted)
                ? "primary"
                : "secondary"
            }
            busy={trial.busy}
            disabled={!hasKey}
            onClick={async () => {
              setResult(null);
              const r = await trial.run(() =>
                api<AdminLiveTest>("/admin/settings/live/test", {
                  json: wanted ?? choiceOf(live),
                }),
              );
              if (!r) return;
              setResult(r);
              if (r.ok) setWanted(null);
              onChanged();
            }}
          >
            Essayer la conversation
          </Button>
          {live.key_source === "admin" && (
            <Button
              variant="ghost"
              onClick={() => {
                setResult(null);
                void run(() =>
                  api("/admin/settings/live/key", { method: "DELETE" }),
                );
              }}
            >
              Retirer la clé
            </Button>
          )}
        </div>
        {trial.error && <Alert tone="danger">{trial.error}</Alert>}
        {result?.error && <Alert tone="danger">{result.error}</Alert>}
        {result?.ok && (
          <Alert tone="ok">
            La conversation marche. ElevenLabs a posé une question à Pilao, et
            sa voix a répondu : « {result.said} »{" "}
            {live.enabled
              ? "Vos clients l'entendent dès maintenant."
              : "Cochez « Active » pour la donner à vos clients."}
          </Alert>
        )}
        {result?.sound && (
          <audio
            controls
            aria-label="Écouter la réponse"
            src={`data:audio/wav;base64,${result.sound}`}
            className="w-full max-w-md"
          />
        )}
      </div>
    </Card>
  );
}

function perMinute(eur: number): string {
  return eur.toLocaleString("fr-FR", {
    style: "currency",
    currency: "EUR",
    maximumFractionDigits: 2,
  });
}
