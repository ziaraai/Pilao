"use client";

import { useEffect, useState } from "react";

import { Badge, Button, Spinner } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import {
  amountText,
  endsText,
  remarks,
  sourceText,
  titleText,
  winnersText,
} from "@/lib/past-awards";
import { formatDate, unbroken } from "@/lib/format";
import type { PastAward, PastAwards } from "@/lib/types";

const AGAIN_MS = 1500; // a search takes two or three seconds
const SHOWN = 3;

/**
 * « Qui a gagné avant » (ADR-096), for a notice (``/tenders/…``) or a dossier (``/bids/…``):
 * searched when it is first shown, then asked again until it is ready.
 */
export function PastAwardsPanel({ of }: { of: string }) {
  const [found, setFound] = useState<PastAwards | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ask, setAsk] = useState({ n: 0, again: false });

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    api<PastAwards>(`${of}/past-awards${ask.again ? "?again=true" : ""}`, {
      method: "POST",
      signal: controller.signal,
    })
      .then((out) => {
        setError(null);
        setFound(out);
        if (out.status === "searching")
          timer = setTimeout(
            () => setAsk((a) => ({ n: a.n + 1, again: false })),
            AGAIN_MS,
          );
      })
      .catch((err: unknown) => {
        if ((err as Error).name !== "AbortError") setError(errorMessage(err));
      });
    return () => {
      controller.abort();
      if (timer) clearTimeout(timer);
    };
  }, [of, ask]);

  const retry = (
    <Button
      variant="secondary"
      onClick={() => {
        setError(null);
        setFound(null);
        setAsk((a) => ({ n: a.n + 1, again: true }));
      }}
    >
      Réessayer
    </Button>
  );
  if (error || found?.status === "error")
    return (
      <div className="flex flex-wrap items-center gap-3">
        <p role="alert" className="text-sm text-slate-800">
          {error ??
            "Les données publiques ne répondent pas pour le moment. Rien n'est perdu : réessayez dans un instant."}
        </p>
        {retry}
      </div>
    );
  if (!found || found.status === "searching")
    return (
      <p
        role="status"
        className="flex items-center gap-2 text-sm text-slate-700"
      >
        <Spinner /> Pilao cherche dans les marchés publiés…
      </p>
    );
  if (found.status === "no_buyer")
    return (
      <p className="text-sm text-slate-700">
        Indiquez d&apos;abord l&apos;acheteur de ce marché : l&apos;analyse du
        DCE le remplit d&apos;habitude toute seule.
      </p>
    );
  return <Found found={found} retry={found.missing.length > 0 && retry} />;
}

function Found({
  found,
  retry,
}: {
  found: PastAwards;
  retry: React.ReactNode;
}) {
  const [all, setAll] = useState(false);
  const others = all ? found.others : found.others.slice(0, SHOWN);
  const nothing = found.before.length === 0 && found.others.length === 0;
  return (
    <div className="space-y-4">
      {nothing ? (
        <p className="text-sm text-slate-700">
          Rien trouvé dans les marchés publiés par{" "}
          {found.buyer_name ?? "cet acheteur"}. Les petits marchés ne sont pas
          toujours publiés.
        </p>
      ) : found.before.length > 0 ? (
        <section aria-label="Marché d'avant" className="space-y-2">
          <h3 className="text-sm font-bold text-brand-navy">
            Sans doute le marché d&apos;avant
          </h3>
          <Awards awards={found.before} />
        </section>
      ) : (
        <p className="text-sm text-slate-700">
          Aucun marché d&apos;avant trouvé pour ce besoin.
        </p>
      )}
      {others.length > 0 && (
        <section aria-label="Autres marchés" className="space-y-2">
          <h3 className="text-sm font-bold text-brand-navy">
            Autres marchés de cet acheteur
          </h3>
          <Awards awards={others} />
          {found.others.length > SHOWN && !all && (
            <Button variant="ghost" onClick={() => setAll(true)}>
              Voir les {found.others.length} marchés
            </Button>
          )}
        </section>
      )}
      {remarks(found).map((text) => (
        <p key={text} className="text-xs text-slate-600">
          {unbroken(text)}
        </p>
      ))}
      {retry}
    </div>
  );
}

function Awards({ awards }: { awards: PastAward[] }) {
  return (
    <ul className="divide-y divide-slate-200 rounded-md border border-slate-300 bg-white">
      {awards.map((a, i) => (
        <Award key={`${a.url}-${a.lot}-${i}`} award={a} />
      ))}
    </ul>
  );
}

function Award({ award: a }: { award: PastAward }) {
  const amount = amountText(a);
  const ends = endsText(a, new Date());
  const facts = [
    a.signed_on && `Signé le ${formatDate(a.signed_on)}`,
    ends.text,
    a.offers != null &&
      `${a.offers} offre${a.offers > 1 ? "s" : ""} reçue${a.offers > 1 ? "s" : ""}`,
  ].filter(Boolean);
  return (
    <li className="flex flex-wrap items-start justify-between gap-x-6 gap-y-1 px-4 py-3">
      <div className="min-w-0 flex-1 basis-72 space-y-1">
        <p className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-slate-900">{winnersText(a)}</span>
          {ends.badge && <Badge tone={ends.tone}>{ends.badge}</Badge>}
        </p>
        <p className="line-clamp-2 text-sm text-slate-700" title={a.title}>
          {titleText(a)}
        </p>
        {a.note && (
          <p className="whitespace-pre-line text-sm text-slate-700">{a.note}</p>
        )}
        <p className="text-xs text-slate-600">
          {facts.join(" · ")} ·{" "}
          {a.url ? (
            <a
              href={a.url}
              target="_blank"
              rel="noopener noreferrer"
              className="underline hover:text-brand-navy"
            >
              {sourceText(a)}
            </a>
          ) : (
            sourceText(a)
          )}
        </p>
      </div>
      {amount.total && (
        <p className="text-right text-sm">
          <span className="block font-semibold text-slate-900">
            {amount.total}
          </span>
          {amount.yearly && (
            <span className="text-xs text-slate-600">soit {amount.yearly}</span>
          )}
        </p>
      )}
    </li>
  );
}
