"use client";

import { useState } from "react";

import { Alert, Button, Card, Field, Input } from "@/components/ui";
import { useAdminAction } from "@/lib/admin-auth";
import { api } from "@/lib/api";
import { formatDateTimeShort, formatEuros } from "@/lib/format";
import { lastLive, livekitSummary } from "@/lib/settings";
import type { AdminLive, AdminLiveKitTest } from "@/lib/types";

type Run = (fn: () => Promise<unknown>) => Promise<boolean>;

const EMPTY = { url: "", key: "", secret: "", code: "" };

/** LiveKit, the second choice of the conversation in real time (ADR-094): the operator's
 * project, a trial in a real room, then the choice. ElevenLabs takes over when it fails. */
export function LiveKitCard({
  live,
  run,
  onChanged,
}: {
  live: AdminLive;
  run: Run;
  onChanged: () => void;
}) {
  const { livekit } = live;
  const [typed, setTyped] = useState(EMPTY);
  const [result, setResult] = useState<AdminLiveKitTest | null>(null);
  const save = useAdminAction();
  const trial = useAdminAction();
  const set = livekit.url !== null;
  const tried = livekit.tried_at !== null;
  const field = (name: keyof typeof EMPTY) => ({
    value: typed[name],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) =>
      setTyped({ ...typed, [name]: e.target.value }),
  });

  return (
    <Card title="LiveKit (second choix)" color="sky" id="livekit">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <p className="text-sm font-semibold text-brand-navy">
              {livekitSummary(live)}
            </p>
            <p className="text-xs text-slate-600">
              La même conversation et la même voix, mais l&apos;appel passe par
              votre projet LiveKit. Environ{" "}
              {formatEuros(livekit.eur_per_minute)} la minute, au lieu de{" "}
              {formatEuros(live.eur_per_minute)}. Si LiveKit ne s&apos;ouvre pas
              ou coupe, ElevenLabs reprend la conversation tout seul.
            </p>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4"
              checked={livekit.enabled}
              disabled={!tried && !livekit.enabled}
              aria-label="Passer par LiveKit"
              onChange={(e) =>
                run(() =>
                  api("/admin/settings/livekit/choice", {
                    method: "PUT",
                    json: { enabled: e.target.checked },
                  }),
                )
              }
            />
            Passer par LiveKit
          </label>
        </div>
        <Alert tone="info">
          Avec LiveKit, ElevenLabs peut garder ce qui est dit dans
          l&apos;historique de votre compte (« History »), alors qu&apos;il
          efface tout quand il s&apos;occupe seul de la conversation. Vous
          pouvez l&apos;y effacer. À garder pour vos essais.
        </Alert>
        <form
          className="space-y-3"
          onSubmit={async (e) => {
            e.preventDefault();
            setResult(null);
            const done = await save.run(() =>
              api("/admin/settings/livekit", { method: "PUT", json: typed }),
            );
            if (done) {
              setTyped(EMPTY);
              onChanged();
            }
          }}
        >
          <Field
            label={set ? "Remplacer l'adresse du projet" : "Adresse du projet"}
            htmlFor="livekit-url"
            hint={
              set
                ? `Projet enregistré : ${livekit.url} (clé ${livekit.key})`
                : "Sur cloud.livekit.io : créez un projet, puis « Settings », « API keys », « Create key ». L'adresse, la clé et le secret y sont affichés ensemble."
            }
          >
            <Input
              id="livekit-url"
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
              placeholder="wss://mon-projet.livekit.cloud"
              {...field("url")}
            />
          </Field>
          <div className="flex flex-wrap gap-3">
            <div className="min-w-0 flex-1 basis-56">
              <Field label="Clé (API key)" htmlFor="livekit-key">
                <Input
                  id="livekit-key"
                  autoComplete="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  placeholder="API…"
                  {...field("key")}
                />
              </Field>
            </div>
            <div className="min-w-0 flex-1 basis-56">
              <Field label="Secret (API secret)" htmlFor="livekit-secret">
                <Input
                  id="livekit-secret"
                  type="password"
                  autoComplete="off"
                  {...field("secret")}
                />
              </Field>
            </div>
            <div className="min-w-0 flex-1 basis-56">
              <Field
                label="Code de l'application d'authentification"
                htmlFor="livekit-code"
              >
                <Input
                  id="livekit-code"
                  autoComplete="one-time-code"
                  autoCapitalize="none"
                  spellCheck={false}
                  {...field("code")}
                />
              </Field>
            </div>
          </div>
          <Button
            type="submit"
            variant={set ? "secondary" : "primary"}
            busy={save.busy}
            disabled={Object.values(typed).some((v) => !v.trim())}
          >
            Vérifier et enregistrer
          </Button>
        </form>
        {save.error && <Alert tone="danger">{save.error}</Alert>}
        {livekit.last && (
          <p
            className={`text-xs ${livekit.last.ok ? "text-slate-600" : "text-red-700"}`}
          >
            {lastLive(livekit.last)}
          </p>
        )}
        {tried && (
          <p className="text-xs text-slate-600">
            Dernier essai réussi le {formatDateTimeShort(livekit.tried_at)}
          </p>
        )}
        {set && (
          <div className="flex flex-wrap gap-2">
            <Button
              variant={tried ? "secondary" : "primary"}
              busy={trial.busy}
              onClick={async () => {
                setResult(null);
                const r = await trial.run(() =>
                  api<AdminLiveKitTest>("/admin/settings/livekit/test", {
                    method: "POST",
                  }),
                );
                if (!r) return;
                setResult(r);
                onChanged();
              }}
            >
              Essayer LiveKit
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                setResult(null);
                void run(() =>
                  api("/admin/settings/livekit", { method: "DELETE" }),
                );
              }}
            >
              Retirer le projet
            </Button>
          </div>
        )}
        {trial.busy && (
          <p role="status" className="text-xs text-slate-600">
            Une vraie conversation est en cours. Cela prend une vingtaine de
            secondes.
          </p>
        )}
        {trial.error && <Alert tone="danger">{trial.error}</Alert>}
        {result?.error && <Alert tone="danger">{result.error}</Alert>}
        {result?.ok && (
          <Alert tone="ok">
            LiveKit marche. Pilao a répondu : « {result.said} » et s&apos;est
            bien entendu.{" "}
            {livekit.enabled
              ? "Vos clients passent par LiveKit dès maintenant."
              : "Cochez « Passer par LiveKit » pour l'utiliser."}
          </Alert>
        )}
        {result?.sound && (
          <audio
            controls
            aria-label="Écouter la réponse par LiveKit"
            src={`data:audio/wav;base64,${result.sound}`}
            className="w-full max-w-md"
          />
        )}
      </div>
    </Card>
  );
}
