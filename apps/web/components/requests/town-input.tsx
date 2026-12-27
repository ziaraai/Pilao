"use client";

import { useEffect, useState } from "react";

import { TYPED } from "@/components/requests/panel";
import { Field, Input } from "@/components/ui";
import { linkApi } from "@/lib/link-api";
import type { Town } from "@/lib/types";

/** A town of France chosen in the list (its name alone is not enough: many share one). */
export function TownInput({
  city,
  postalCode,
  onPick,
}: {
  city: string | null;
  postalCode: string | null;
  onPick: (town: Town | null) => void;
}) {
  const picked = city && postalCode ? `${city} (${postalCode})` : null;
  const [typed, setTyped] = useState(picked ?? city ?? "");
  const [found, setFound] = useState<{ q: string; towns: Town[] }>({
    q: "",
    towns: [],
  });
  const q = typed.trim();
  const looking = !picked && q.length >= 2;

  useEffect(() => {
    if (!looking) return;
    let stale = false;
    const timer = setTimeout(async () => {
      try {
        const towns = await linkApi<Town[]>(
          `/client-requests/towns?q=${encodeURIComponent(q)}`,
        );
        if (!stale) setFound({ q, towns });
      } catch {
        // no network for now: typing again asks again
      }
    }, 200);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [q, looking]);

  return (
    <div>
      <Field
        label="Ville ou code postal du lieu"
        htmlFor="request-town"
        hint={picked ? undefined : "Choisissez la ville dans la liste."}
      >
        <Input
          id="request-town"
          className={TYPED}
          autoComplete="off"
          value={typed}
          maxLength={100}
          placeholder="ex. 42000 ou Saint-Étienne"
          onChange={(e) => {
            setTyped(e.target.value);
            if (picked) onPick(null);
          }}
        />
      </Field>
      {looking && found.q === q && (
        <ul
          aria-label="Villes trouvées"
          className="mt-1 max-h-60 divide-y divide-slate-200 overflow-y-auto rounded-md ring-1 ring-slate-300"
        >
          {found.towns.map((t) => (
            <li key={`${t.postal_code}${t.name}`}>
              <button
                type="button"
                className="min-h-11 w-full px-3 py-2 text-left text-sm hover:bg-slate-50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-navy"
                onClick={() => {
                  setTyped(`${t.name} (${t.postal_code})`);
                  onPick(t);
                }}
              >
                {t.name} <span className="text-slate-500">{t.postal_code}</span>
              </button>
            </li>
          ))}
          {found.towns.length === 0 && (
            <li className="px-3 py-2 text-sm text-slate-600">
              Aucune ville trouvée : essayez le code postal.
            </li>
          )}
        </ul>
      )}
    </div>
  );
}
