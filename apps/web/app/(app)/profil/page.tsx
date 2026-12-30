"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useRef, useState } from "react";

import { AskSomeone } from "@/components/ask-someone";
import { UsualCommitments } from "@/components/profile/commitments";
import { CrmProposalsCard } from "@/components/profile/crm-proposals";
import { EssentialsCard } from "@/components/profile/essentials";
import { CompanyIdentity } from "@/components/profile/company-identity";
import { CadencesCard } from "@/components/profile/cadences";
import { DceMailCard } from "@/components/dce-mail";
import { DocumentSettingsCards } from "@/components/profile/document-settings";
import { DceRetrievalSettings } from "@/components/profile/dce-retrieval";
import { DataRights } from "@/components/profile/data-rights";
import { HeadcountCard } from "@/components/profile/headcount";
import { PlanCredits } from "@/components/profile/plan-credits";
import { ProfilePrefill } from "@/components/profile/prefill";
import { Members } from "@/components/profile/members";
import { PriceListCard } from "@/components/profile/price-list";
import { RatesCard } from "@/components/profile/rates";
import { References } from "@/components/profile/references";
import { ProfileList } from "@/components/profile/profile-list";
import { WatchSettings } from "@/components/profile/watch-settings";
import { Alert, Card, Loading, PageTitle } from "@/components/ui";
import { useMe } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { hasModule, visibleProfileTabs } from "@/lib/modules";
import {
  CERTIFICATION_COLUMNS,
  EQUIPMENT_COLUMNS,
  FACT_COLUMNS,
  HUMAN_RESOURCE_COLUMNS,
  PERSON_COLUMNS,
  PRODUCT_COLUMNS,
} from "@/lib/profile-columns";
import type { Completeness, Profile, Trade } from "@/lib/types";

// One tab per part of the profile; `keys` are the completeness items it holds.
const TABS = [
  { id: "identite", label: "Identité", keys: ["identity"] },
  {
    id: "veille",
    label: "Métiers et veille",
    keys: ["trades", "watch", "departments"],
  },
  { id: "chiffre-affaires", label: "Chiffre d'affaires", keys: ["revenue"] },
  { id: "moyens", label: "Moyens", keys: ["human_resources", "equipment"] },
  { id: "engagements", label: "Engagements", keys: [] },
  { id: "certifications", label: "Certifications", keys: ["certifications"] },
  { id: "references", label: "Références", keys: ["references"] },
  { id: "facturation", label: "Devis et factures", keys: [] },
  { id: "utilisateurs", label: "Utilisateurs", keys: [] },
  { id: "formule", label: "Formule et crédits", keys: [] },
  { id: "donnees", label: "Vos données", keys: [] },
] as const;
type TabId = (typeof TABS)[number]["id"];

function tabOf(key: string): TabId {
  return (
    TABS.find((t) => (t.keys as readonly string[]).includes(key))?.id ??
    "identite"
  );
}

export default function ProfilePage() {
  return (
    <Suspense fallback={<Loading />}>
      <ProfileTabs />
    </Suspense>
  );
}

function ProfileTabs() {
  const { me } = useMe();
  const watch = hasModule(me.modules, "veille"); // without it, only the trades of that tab
  const answers = hasModule(me.modules, "reponse"); // the prefill reads its document base
  const crm = hasModule(me.modules, "crm"); // the costs, for the margin of its quotes
  const reads = answers || crm; // a photo or a file fills a line (ADR-101)
  const prices = (answers || crm) && me.sees_prices; // rates and price list (ADR-058, 066)
  const shown = visibleProfileTabs(
    me.modules,
    TABS.map((t) => t.id),
    me.sees_prices,
  );
  const tabsShown = TABS.filter((t) => shown.includes(t.id));
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const profile = useApi<Profile>("/profile");
  const trades = useApi<Trade[]>("/profile/trades");
  const completeness = useApi<Completeness>("/profile/completeness");
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const [version, setVersion] = useState(0); // lines added from the documents: reload the lists
  const [changes, setChanges] = useState(0); // the 8 pieces of information are read again
  const changed = () => {
    completeness.reload();
    setChanges((n) => n + 1);
  };
  // lines taken from the CRM: the lists are read again too
  const taken = () => {
    changed();
    setVersion((v) => v + 1);
  };

  // answers from a Word: the company's own fields too
  const filled = () => {
    profile.reload();
    taken();
  };

  const asked = params.get("onglet");
  const current: TabId = tabsShown.some((t) => t.id === asked)
    ? (asked as TabId)
    : "identite";
  // The tab is in the address: a reload or a link (« Annuler ou exporter ») opens it.
  const open = (id: TabId) =>
    router.replace(`${pathname}?onglet=${id}`, { scroll: false });
  // from a list above the tabs, the page goes down to what is to be filled
  const openAt = (id: TabId) => {
    open(id);
    tabs.current[tabsShown.findIndex((t) => t.id === id)]?.scrollIntoView({
      behavior: "smooth",
      block: "start",
      inline: "center",
    });
  };

  if (profile.error || trades.error)
    return <Alert tone="danger">{profile.error ?? trades.error}</Alert>;
  if (!profile.data || !trades.data) return <Loading />;
  const c = completeness.data ?? profile.data.completeness;
  const keys = c.missing_keys ?? [];
  const missingIn = (id: TabId) => keys.filter((k) => tabOf(k) === id).length;

  function onKeyDown(e: React.KeyboardEvent, index: number) {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = (index + step + tabsShown.length) % tabsShown.length;
    open(tabsShown[next].id);
    tabs.current[next]?.focus();
  }

  return (
    <div className="space-y-6">
      <PageTitle
        title="Profil de l'entreprise"
        subtitle={`${me.org.name} — SIRET ${me.org.siret}`}
        icon="profile"
        color="brand"
      />
      <Card title={`Profil complet à ${c.pct} %`} color="brand">
        <div
          className="h-3 w-full overflow-hidden rounded-full bg-slate-200"
          role="progressbar"
          aria-valuenow={c.pct}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label="Complétude du profil"
        >
          <div
            className="h-full bg-brand-green transition-all"
            style={{ width: `${c.pct}%` }}
          />
        </div>
        {c.missing.length > 0 ? (
          <div className="mt-3">
            <p className="text-sm text-slate-700">À compléter :</p>
            <ul className="mt-2 flex flex-wrap gap-2">
              {c.missing.map((label, i) => (
                <li key={label}>
                  <button
                    type="button"
                    onClick={() => openAt(tabOf(keys[i] ?? ""))}
                    className="rounded-full bg-amber-50 px-3 py-1 text-xs font-medium text-amber-900 ring-1 ring-inset ring-amber-200 hover:bg-amber-100"
                  >
                    {label}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <p className="mt-3 text-sm text-slate-700">
            Votre profil est complet : vos mémoires pourront s&apos;appuyer sur
            toutes vos informations.
          </p>
        )}
        {reads && (
          <div className="mt-3">
            <AskSomeone path="/profile/word" onSaved={filled} />
          </div>
        )}
        <p className="mt-3 text-xs text-slate-500">
          Seules les informations saisies ici sont utilisées dans vos mémoires :
          rien n&apos;est inventé.
        </p>
      </Card>

      {answers && (
        <EssentialsCard
          version={String(changes)}
          prices={me.sees_prices}
          onOpen={(tab) => openAt(tab as TabId)}
        />
      )}

      {answers && <ProfilePrefill onAdded={taken} />}

      <div
        role="tablist"
        aria-label="Parties du profil"
        className="-mx-4 flex gap-1 overflow-x-auto overflow-y-hidden border-b-2 border-slate-300 px-4 [scrollbar-width:none] lg:mx-0 lg:flex-wrap lg:px-0"
      >
        {tabsShown.map((t, i) => {
          const selected = t.id === current;
          const missing = missingIn(t.id);
          return (
            <button
              key={t.id}
              ref={(el) => {
                tabs.current[i] = el;
              }}
              type="button"
              role="tab"
              id={`tab-${t.id}`}
              aria-selected={selected}
              aria-controls={`panel-${t.id}`}
              tabIndex={selected ? 0 : -1}
              onClick={() => open(t.id)}
              onKeyDown={(e) => onKeyDown(e, i)}
              className={`-mb-0.5 inline-flex shrink-0 scroll-mt-20 items-center gap-2 whitespace-nowrap rounded-t-md border-b-2 px-3 py-2.5 text-sm ${selected ? "border-brand-green bg-[#dcfbf1] font-bold text-brand-navy" : "border-transparent font-medium text-slate-700 hover:bg-white hover:text-slate-900"}`}
            >
              {t.id === "veille" && !watch ? "Métiers" : t.label}
              {missing > 0 && (
                <span
                  className="rounded-full bg-amber-100 px-1.5 text-xs font-semibold text-amber-900"
                  aria-label={`${missing} à compléter`}
                >
                  {missing}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <div
        key={`${current}-${version}`}
        role="tabpanel"
        id={`panel-${current}`}
        aria-labelledby={`tab-${current}`}
        className="space-y-6"
      >
        {current === "identite" && <CompanyIdentity />}
        {current === "identite" && answers && <DceMailCard />}
        {current === "identite" && answers && <DceRetrievalSettings />}
        {current === "chiffre-affaires" && prices && (
          <RatesCard withLabour={crm} />
        )}
        {current === "chiffre-affaires" && answers && <CadencesCard />}
        {current === "chiffre-affaires" && prices && (
          <PriceListCard withCost={crm} />
        )}
        {(current === "veille" ||
          (current === "chiffre-affaires" && me.sees_prices)) && (
          <WatchSettings
            key={current} // a fresh form from the saved profile on each tab
            part={current === "veille" ? "watch" : "revenue"}
            watch={watch}
            profile={profile.data}
            trades={trades.data}
            onSaved={(p) => {
              profile.setData(p);
              changed();
            }}
          />
        )}
        {current === "moyens" && (
          <>
            {crm && (
              <CrmProposalsCard
                kinds={["staff", "equipment", "product"]}
                onChange={taken}
              />
            )}
            <ProfileList
              title="Encadrement"
              path="/profile/people"
              read={reads ? "person" : undefined}
              columns={PERSON_COLUMNS}
              onChange={changed}
              add="Ajouter une personne"
              intro="Qui dirige vos chantiers. Seuls les noms des personnes qui sont d'accord vont dans vos dossiers."
              emptyText="Personne pour l'instant : ajoutez le responsable de chantier et son suppléant."
              badgeOf={(p) =>
                p.agreed
                  ? null
                  : { label: "Accord à demander", tone: "warning" }
              }
            />
            <HeadcountCard version={String(changes)} onMerged={taken} />
            <ProfileList
              title="Moyens humains"
              path="/profile/human-resources"
              onChange={changed}
              add="Ajouter une équipe"
              excel={{
                what: "ligne(s) de moyens humains",
                id: "human-resources-import",
              }}
              emptyText="Aucun moyen humain : ajoutez vos équipes (ex. 12 agents de service)."
              columns={HUMAN_RESOURCE_COLUMNS}
            />
            <ProfileList
              title="Moyens matériels"
              path="/profile/equipment"
              read={reads ? "equipment" : undefined}
              onChange={changed}
              add="Ajouter un matériel"
              excel={{ what: "ligne(s) de matériel", id: "equipment-import" }}
              emptyText="Aucun matériel : ajoutez vos machines (ex. autolaveuse)."
              columns={EQUIPMENT_COLUMNS}
            />
            <ProfileList
              title="Produits d'entretien"
              path="/profile/products"
              read={reads ? "product" : undefined}
              columns={PRODUCT_COLUMNS}
              onChange={changed}
              add="Ajouter un produit"
              emptyText="Aucun produit : ajoutez ceux que vous utilisez, avec leur fiche de sécurité."
            />
          </>
        )}
        {current === "engagements" && (
          <>
            <UsualCommitments onChange={changed} />
            <ProfileList
              title="Vos autres engagements"
              path="/profile/facts"
              columns={FACT_COLUMNS}
              extra={{ kind: "commitment" }}
              onChange={changed}
              add="Ajouter un engagement"
              emptyText="Aucun autre engagement."
            />
            <ProfileList
              title="Autres informations"
              path="/profile/facts"
              columns={FACT_COLUMNS}
              extra={{ kind: "other" }}
              onChange={changed}
              add="Ajouter une information"
              intro="Ce qui revient dans vos dossiers et n'a pas de place ailleurs."
              emptyText="Rien pour l'instant."
            />
          </>
        )}
        {current === "certifications" && (
          <ProfileList
            title="Certifications"
            path="/profile/certifications"
            onChange={changed}
            add="Ajouter une certification"
            emptyText="Aucune certification (ISO 9001, Qualipropre…)."
            columns={CERTIFICATION_COLUMNS}
          />
        )}
        {current === "references" && (
          <>
            {crm && <CrmProposalsCard kinds={["reference"]} onChange={taken} />}
            <References onChange={changed} />
          </>
        )}
        {current === "facturation" && <DocumentSettingsCards crm={crm} />}
        {current === "utilisateurs" && <Members />}
        {current === "formule" && <PlanCredits />}
        {current === "donnees" && <DataRights />}
      </div>
    </div>
  );
}
