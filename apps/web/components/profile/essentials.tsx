"use client";

import Link from "next/link";

import { Alert, Button, Card } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { Essentials } from "@/lib/types";

/**
 * « Ces 8 informations servent dans presque tous les appels d'offres » (US-1.8, ADR-099): shown
 * first in the profile, each with the place where it is typed. « Plus tard » folds it for the
 * whole company; it goes away by itself once everything is given.
 */
export function EssentialsCard({
  version,
  prices,
  onOpen,
}: {
  /** Changes when the profile does: read again. */
  version: string;
  prices: boolean;
  onOpen: (tab: string) => void;
}) {
  const state = useApi<Essentials>(`/profile/essentials?v=${version}`);
  const fold = useAction();
  if (!state.data) return null;
  const { items, hidden } = state.data;
  const left = items.filter((i) => !i.done).length;
  if (left === 0) return null;

  async function show(shown: boolean) {
    const next = await fold.run(() =>
      api<Essentials>("/profile/essentials", {
        method: "PUT",
        json: { hidden: !shown },
      }),
    );
    if (next) state.setData(next);
  }

  if (hidden)
    return (
      <p className="text-sm text-slate-700">
        {left} information{left > 1 ? "s" : ""} utile{left > 1 ? "s" : ""} dans
        presque tous les appels d&apos;offres manque{left > 1 ? "nt" : ""}{" "}
        encore.{" "}
        <button
          type="button"
          className="font-semibold text-sky-800 underline"
          onClick={() => show(true)}
        >
          Voir la liste
        </button>
      </p>
    );
  return (
    <Card
      title="Ces 8 informations servent dans presque tous les appels d'offres"
      color="green"
      actions={
        <Button variant="ghost" busy={fold.busy} onClick={() => show(false)}>
          Plus tard
        </Button>
      }
    >
      <p className="text-sm text-slate-700">
        Saisies une seule fois, elles remplissent ensuite vos mémoires et vos
        documents. L&apos;ordre est une proposition.
      </p>
      {fold.error && <Alert tone="danger">{fold.error}</Alert>}
      <ol className="mt-3 grid gap-x-6 @2xl/page:grid-cols-2">
        {items.map((item, i) => (
          <li
            key={item.key}
            className="flex items-start justify-between gap-3 border-b border-slate-200 py-2 text-sm"
          >
            <span className="min-w-0">
              <span
                className={
                  item.done ? "text-slate-600" : "font-semibold text-slate-900"
                }
              >
                {i + 1}. {item.label}
              </span>
              {!item.done && item.detail && (
                <span className="block text-slate-600">{item.detail}</span>
              )}
            </span>
            {item.done ? (
              <span className="shrink-0 font-semibold text-emerald-800">
                ✓ Rempli
              </span>
            ) : item.where === "vault" ? (
              <Link
                href="/coffre-fort"
                aria-label={`Remplir : ${item.label}`}
                className="shrink-0 font-semibold text-sky-800 underline"
              >
                Remplir
              </Link>
            ) : item.where === "chiffre-affaires" && !prices ? (
              <span className="shrink-0 text-slate-600">
                Par un compte qui voit les prix
              </span>
            ) : (
              <button
                type="button"
                aria-label={`Remplir : ${item.label}`}
                className="shrink-0 font-semibold text-sky-800 underline"
                onClick={() => onOpen(item.where)}
              >
                Remplir
              </button>
            )}
          </li>
        ))}
      </ol>
    </Card>
  );
}
