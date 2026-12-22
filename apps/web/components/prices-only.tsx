"use client";

import { Card } from "@/components/ui";
import { useMe } from "@/lib/auth";

/** Whether this account sees the prices, the costs and the margins (ADR-066). The API is the
 * authority (`prices_hidden`, amounts emptied): the screens only leave out what would be empty. */
export function useSeesPrices(): boolean {
  return useMe().me.sees_prices;
}

/** Something made of prices, left out for an account that does not see them. */
export function PricesOnly({ children }: { children: React.ReactNode }) {
  return useSeesPrices() ? <>{children}</> : null;
}

/** A page made of prices: reached by a link without the right, it says who to ask. */
export function PricesGate({ children }: { children: React.ReactNode }) {
  if (useSeesPrices()) return <>{children}</>;
  return (
    <div className="mx-auto max-w-xl" data-prices-off>
      <Card title="Réservé" color="slate">
        <p className="text-sm text-slate-800">
          Réservé aux comptes qui voient les prix. Demandez à un administrateur
          de votre entreprise.
        </p>
      </Card>
    </div>
  );
}
