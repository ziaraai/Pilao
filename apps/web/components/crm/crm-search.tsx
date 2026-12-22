"use client";

import Link from "next/link";

import { SearchBox, useListFilters } from "@/components/crm/list-filters";
import { Alert, Badge, Card, Loading } from "@/components/ui";
import { SEARCH_KINDS, moreHref } from "@/lib/crm-search";
import { useApi } from "@/lib/hooks";
import { apiAddress } from "@/lib/list-filters";
import type { CrmSearchResult } from "@/lib/types";

/** « Rechercher »: one field for the whole company, the records found under it. The words stay
 * in the address: « Précédent » from a record gives the results back. */
export function CrmSearch() {
  const [filters, setFilters] = useListFilters([], "");
  const { q } = filters;
  const found = useApi<CrmSearchResult>(
    q ? apiAddress("/crm/search", {}, { q }) : null,
  );
  return (
    <div className="space-y-3">
      <SearchBox
        value={q}
        onChange={(text) => setFilters({ q: text })}
        label="Rechercher dans le CRM"
        placeholder="Rechercher un client, un contrat, un chantier, un numéro…"
        className="w-full"
      />
      {q && (
        <Card title={`Résultats pour « ${q} »`} color="green">
          {found.error ? (
            <Alert tone="danger">{found.error}</Alert>
          ) : !found.data ? (
            <Loading />
          ) : found.data.items.length === 0 ? (
            <p className="text-sm text-slate-700">
              Rien ne correspond. Essayez un seul mot, ou le début d&apos;un
              nom.
            </p>
          ) : (
            <div className="space-y-3">
              <ul
                className="divide-y divide-slate-100"
                aria-busy={found.loading}
              >
                {found.data.items.map((item) => (
                  <li key={`${item.kind}-${item.id}`}>
                    <Link
                      href={item.href}
                      className="flex min-h-11 flex-wrap items-center gap-x-3 gap-y-1 py-2 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-brand-navy"
                    >
                      <Badge tone="neutral">
                        {SEARCH_KINDS[item.kind].one}
                      </Badge>
                      <span className="font-semibold text-brand-navy">
                        {item.title}
                      </span>
                      <span className="text-sm text-slate-600">
                        {item.detail}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
              {found.data.more.length > 0 && (
                <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
                  {found.data.more.map((kind) => (
                    <Link
                      key={kind}
                      href={moreHref(kind, q)}
                      className="font-semibold text-brand-navy underline"
                    >
                      Voir {SEARCH_KINDS[kind].all}
                    </Link>
                  ))}
                </p>
              )}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
