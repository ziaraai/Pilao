"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useState } from "react";

import { ListFilterBar, useListFilters } from "@/components/crm/list-filters";
import { MailInbox } from "@/components/dce-mail";
import { BidMenu, setArchived } from "@/components/dossier/bid-menu";
import { NewDossier } from "@/components/dossier/new-dossier";
import { Notice, type NoticeText } from "@/components/notice";
import {
  Alert,
  Badge,
  Button,
  Card,
  Empty,
  Loading,
  PageTitle,
  tableHead,
  tableRow,
} from "@/components/ui";
import {
  BID_TABS,
  type BidTab,
  countdown,
  countTabs,
  inTab,
  progressOf,
} from "@/lib/bids";
import { KIND_LABELS } from "@/lib/consultation";
import { formatDate, formatDateTimeShort } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { BID_STATUS } from "@/lib/labels";
import type { Bid, BidItem } from "@/lib/types";

const GRID =
  "@2xl/page:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_9rem_7rem_2.5rem]";
const STATUS_COLOR: Record<string, string> = {
  to_review: "bg-slate-100 text-slate-700 ring-slate-300",
  in_progress: "bg-blue-100 text-blue-800 ring-blue-300",
  submitted: "bg-violet-100 text-violet-800 ring-violet-300",
  won: "bg-emerald-100 text-emerald-800 ring-emerald-300",
  lost: "bg-red-50 text-red-800 ring-red-200",
  dropped: "bg-slate-100 text-slate-600 ring-slate-300",
};
const NOTHING: Record<BidTab, string> = {
  "en-cours": "Aucun dossier en cours.",
  deposes:
    "Aucune offre en attente de résultat. Un dossier vient ici quand vous indiquez avoir déposé l'offre.",
  termines: "Aucun dossier terminé : gagné, perdu ou abandonné.",
  archives:
    "Rien d'archivé. Un dossier archivé vient ici avec tout ce qu'il contient, et se remet en un clic.",
};

export default function BidsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Dossiers />
    </Suspense>
  );
}

function Dossiers() {
  const router = useRouter();
  const path = usePathname();
  const params = useSearchParams();
  const bids = useApi<BidItem[]>("/bids");
  const [filters, change] = useListFilters(BID_TABS, "en-cours");
  const [notice, setNotice] = useState<NoticeText | null>(null);
  const hush = useCallback(() => setNotice(null), []);
  const [now] = useState(() => new Date());

  const all = bids.data ?? [];
  const tab = filters.filter as BidTab;
  const counts = countTabs(all, filters.q);
  const { rows, passed } = inTab(all, tab, filters.q, now);
  const elsewhere = BID_TABS.filter((t) => t.id !== tab && counts[t.id] > 0);
  const first = bids.data?.length === 0;
  const creating = first || params.get("nouveau") === "1";

  function showForm(open: boolean) {
    const next = new URLSearchParams(params.toString());
    if (open) next.set("nouveau", "1");
    else next.delete("nouveau");
    const query = next.toString();
    router.replace(query ? `${path}?${query}` : path, { scroll: false });
  }

  /** The line moves at once; its progress is read again just after. */
  function changed(bid: Bid) {
    bids.setData(all.map((b) => (b.id === bid.id ? { ...b, ...bid } : b)));
    bids.reload();
  }

  const list = (items: BidItem[]) => (
    <ul>
      {items.map((b) => (
        <Row
          key={b.id}
          bid={b}
          now={now}
          onChanged={changed}
          onDeleted={() => {
            bids.setData(all.filter((o) => o.id !== b.id));
            setNotice({ text: `« ${b.title} » est supprimé.` });
          }}
          onNotice={setNotice}
        />
      ))}
    </ul>
  );

  return (
    <div className="space-y-6">
      <PageTitle
        title="Dossiers de réponse"
        subtitle="Un dossier par appel d'offres, ou par entreprise qui demande un devis."
        icon="bids"
        color="blue"
        actions={
          !creating && (
            <Button onClick={() => showForm(true)}>Nouveau dossier</Button>
          )
        }
      />
      {creating && (
        <NewDossier onClose={first ? undefined : () => showForm(false)} />
      )}
      <MailInbox
        bids={all.filter((b) => !b.archived_at)}
        onFiled={(id) => router.push(`/dossiers/${id}`)}
      />
      {bids.error && <Alert tone="danger">{bids.error}</Alert>}
      {!bids.data ? (
        !bids.error && <Loading />
      ) : first ? (
        <Empty>
          Aucun dossier pour l&apos;instant : créez le premier ci-dessus.
        </Empty>
      ) : (
        <>
          <ListFilterBar
            label="Dossiers à afficher"
            options={BID_TABS.map((t) => ({
              id: t.id,
              label: `${t.label} (${counts[t.id]})`,
            }))}
            value={filters}
            onChange={change}
            search={{
              label: "Rechercher un dossier",
              placeholder: "Intitulé, acheteur, référence…",
            }}
          />
          {rows.length + passed.length === 0 && (
            <Empty>
              {filters.q ? "Aucun dossier avec ces mots ici." : NOTHING[tab]}
              {filters.q &&
                elsewhere.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => change({ filter: t.id })}
                    className="ml-2 font-semibold text-brand-navy underline"
                  >
                    {counts[t.id]} dans « {t.label} »
                  </button>
                ))}
            </Empty>
          )}
          {rows.length > 0 && (
            <Card flush>
              <div
                aria-hidden="true"
                className={`hidden gap-x-4 px-5 py-2 @2xl/page:grid ${GRID} ${tableHead}`}
              >
                <span>Dossier</span>
                <span>Avancement</span>
                <span>Date limite</span>
                <span>Statut</span>
                <span />
              </div>
              {list(rows)}
            </Card>
          )}
          {passed.length > 0 && (
            <Card
              id="dates-passees"
              title={`Date limite passée (${passed.length})`}
              color="red"
              flush
            >
              <p className="border-b border-slate-200 px-5 py-2.5 text-sm text-slate-700">
                Offre envoyée ? Changez le statut. Date reportée ? Indiquez la
                nouvelle. Sinon, archivez.
              </p>
              {list(passed)}
            </Card>
          )}
        </>
      )}
      <Notice notice={notice} onClose={hush} />
    </div>
  );
}

function Row({
  bid,
  now,
  onChanged,
  onDeleted,
  onNotice,
}: {
  bid: BidItem;
  now: Date;
  onChanged: (bid: Bid) => void;
  onDeleted: () => void;
  onNotice: (notice: NoticeText) => void;
}) {
  const left = countdown(bid, now);
  const stands = progressOf(bid);
  const action = useAction();
  return (
    <li
      className={`relative grid grid-cols-[minmax(0,1fr)_2.5rem] items-center gap-x-4 gap-y-2 px-5 py-3 hover:bg-blue-50/60 ${GRID} ${tableRow}`}
    >
      <div className="min-w-0">
        {/* the whole line opens the dossier */}
        <Link
          href={`/dossiers/${bid.id}`}
          className="font-semibold break-words text-brand-navy underline-offset-2 after:absolute after:inset-0 hover:underline"
        >
          {bid.title}
        </Link>
        <p className="text-sm text-slate-600">
          {bid.kind === "consultation" && (
            <span className="mr-2 inline-flex rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-semibold text-emerald-800 ring-1 ring-emerald-300 ring-inset">
              {KIND_LABELS.consultation}
            </span>
          )}
          {bid.buyer_name ??
            (bid.kind === "consultation"
              ? "Client non renseigné"
              : "Acheteur non renseigné")}
        </p>
      </div>
      {/* beside the title on a phone, at the end of the line on a computer */}
      <div className="relative z-10 self-start @2xl/page:order-last @2xl/page:self-center">
        <BidMenu
          bid={bid}
          onChanged={onChanged}
          onDeleted={onDeleted}
          onNotice={onNotice}
        />
      </div>
      <div className="col-span-2 min-w-0 @2xl/page:col-span-1">
        <div
          className="flex items-center gap-2"
          role="img"
          aria-label={`${stands.done} étapes faites sur ${stands.total}`}
        >
          <span className="flex w-24 gap-1">
            {Array.from({ length: stands.total }, (_, i) => (
              <span
                key={i}
                className={`h-1.5 flex-1 rounded-full ${i < stands.done ? "bg-emerald-500" : "bg-slate-200"}`}
              />
            ))}
          </span>
          <span className="text-xs text-slate-500">
            {stands.done}/{stands.total}
          </span>
        </div>
        {stands.text && (
          <p className="mt-1 text-sm text-slate-700">{stands.text}</p>
        )}
      </div>
      <div className="col-span-2 flex flex-wrap items-center gap-x-2 gap-y-1 @2xl/page:col-span-1 @2xl/page:block">
        {left && <Badge tone={left.tone}>{left.text}</Badge>}
        <p className="text-xs text-slate-600 @2xl/page:mt-1">
          {bid.deadline_at ? (
            <>
              <span className="@2xl/page:hidden">Date limite : </span>
              {formatDateTimeShort(bid.deadline_at)}
            </>
          ) : (
            "Date limite à préciser"
          )}
        </p>
        <span className="ml-auto @2xl/page:hidden">
          <Status status={bid.status} />
        </span>
      </div>
      <div className="hidden @2xl/page:block">
        <Status status={bid.status} />
      </div>
      {bid.archived_at && (
        <div className="relative z-10 col-span-2 flex flex-wrap items-center gap-3 @2xl/page:order-last @2xl/page:col-span-full">
          <Button
            variant="secondary"
            busy={action.busy}
            onClick={async () => {
              const back = await action.run(() => setArchived(bid.id, false));
              if (!back) return;
              onChanged(back);
              onNotice({ text: `« ${bid.title} » est remis.` });
            }}
          >
            Remettre
          </Button>
          <span className="text-xs text-slate-500">
            Archivé le {formatDate(bid.archived_at)}
          </span>
          {action.error && <Alert tone="danger">{action.error}</Alert>}
        </div>
      )}
    </li>
  );
}

function Status({ status }: { status: string }) {
  return (
    <span
      className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset ${STATUS_COLOR[status] ?? STATUS_COLOR.to_review}`}
    >
      {BID_STATUS[status] ?? status}
    </span>
  );
}
