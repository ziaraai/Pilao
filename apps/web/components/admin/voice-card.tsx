"use client";

import { useState } from "react";

import { Alert, Button, Card } from "@/components/ui";
import { useAdminAction } from "@/lib/admin-auth";
import { api } from "@/lib/api";
import { formatDateTimeShort } from "@/lib/format";
import { voiceSummary } from "@/lib/settings";
import type { AdminVoice, AdminVoiceTest } from "@/lib/types";

type Run = (fn: () => Promise<unknown>) => Promise<boolean>;

/** The assistant's voice (ADR-071): a trial says a sentence, writes it down again, and keeps
 * what worked; then the switch puts the microphone in every company's assistant. */
export function VoiceCard({
  voice,
  run,
  onTried,
}: {
  voice: AdminVoice;
  run: Run;
  onTried: () => void;
}) {
  const [result, setResult] = useState<AdminVoiceTest | null>(null);
  const trial = useAdminAction();
  const tried = voice.tried_at !== null;

  return (
    <Card title="Voix de l'assistant" color="sky" id="voix">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <p className="text-sm font-semibold text-brand-navy">
              {voiceSummary(voice)}
            </p>
            <p className="text-xs text-slate-600">
              Pour les entreprises qui ont le module Assistant : une question
              dite au micro est écrite, puis la réponse est lue. Aucun son
              n&apos;est gardé.
            </p>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4"
              checked={voice.enabled}
              disabled={!tried}
              aria-label="Voix de l'assistant active"
              onChange={(e) =>
                run(() =>
                  api("/admin/settings/voice", {
                    method: "PUT",
                    json: { enabled: e.target.checked },
                  }),
                )
              }
            />
            Active
          </label>
        </div>
        {voice.tried_at && (
          <p className="text-xs [overflow-wrap:anywhere] text-slate-600">
            Dernier essai réussi le {formatDateTimeShort(voice.tried_at)} —
            écoute : <span className="font-mono">{voice.listen_model}</span>,
            voix : <span className="font-mono">{voice.speak_model}</span> (
            <span className="font-mono">{voice.voice}</span>)
          </p>
        )}
        <Button
          variant={tried ? "secondary" : "primary"}
          busy={trial.busy}
          onClick={async () => {
            setResult(null);
            const r = await trial.run(() =>
              api<AdminVoiceTest>("/admin/settings/voice/test", {
                method: "POST",
              }),
            );
            if (!r) return;
            setResult(r);
            onTried();
          }}
        >
          Essayer la voix
        </Button>
        {trial.error && <Alert tone="danger">{trial.error}</Alert>}
        {result?.error && <Alert tone="danger">{result.error}</Alert>}
        {result?.ok && (
          <Alert tone="ok">
            La voix marche. Phrase dite : « {result.said} » Phrase comprise : «{" "}
            {result.heard} »
          </Alert>
        )}
        {result?.sound && (
          <audio
            controls
            aria-label="Écouter la voix"
            src={`data:audio/mpeg;base64,${result.sound}`}
            className="w-full max-w-md"
          />
        )}
      </div>
    </Card>
  );
}
