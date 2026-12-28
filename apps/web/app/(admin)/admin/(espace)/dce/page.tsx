"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import {
  ByHand,
  Choice,
  Collected,
  OtherNotices,
  RobotCard,
} from "@/components/admin/dce-library";
import { DceDeskCard } from "@/components/admin/dce-desk-card";
import { UploadsElsewhere } from "@/components/admin/dce-files";
import { AdminTitle, Loaded, Tile } from "@/components/admin/ui";
import { Alert, Loading } from "@/components/ui";
import { useAdmin, useAdminAction, useAdminApi } from "@/lib/admin-auth";
import { api, apiDone } from "@/lib/api";
import {
  TRADES,
  askedNotice,
  handRows,
  openNotice,
  sizeLabel,
} from "@/lib/dce-library";
import type { AdminDceLibrary, AdminDceRank, AdminDceTrade } from "@/lib/types";

const WINDOWS = [7, 30, 90].map((d) => ({ value: d, label: `${d} jours` }));
const REFRESH_MS = 20_000; // while the robot works
const CHECK_MS = 5_000; // while a DCE is being checked

/**
 * « Tous les DCE » (ADR-063): the DCE of every open notice. The robot takes the ones it may at
 * night; the others are taken here, one after the other, the clients' dossiers first (ADR-064);
 * everything downloads in one ZIP. Each DCE is then available to every company.
 */
export default function AdminDcePage() {
  return (
    <Suspense fallback={<Loading />}>
      <DceLibrary />
    </Suspense>
  );
}

function DceLibrary() {
  const router = useRouter();
  const params = useSearchParams();
  const { reloadNotifications } = useAdmin();
  const [trade, setTrade] = useState<AdminDceTrade>("cleaning");
  const [days, setDays] = useState(30);
  const [chosen, setChosen] = useState<string | null>(null);
  const [rank, setRank] = useState<AdminDceRank | null>(null);
  // the last DCE given to the companies: out of the list at once, before it is read again
  const [given, setGiven] = useState<{
    id: string;
    title: string;
    files: number;
  } | null>(null);
  const data = useAdminApi<AdminDceLibrary>(
    `/admin/dce-library?trade=${trade}&days=${days}${rank ? `&rank=${rank}` : ""}`,
  );
  const act = useAdminAction();
  const { reload } = data;

  // From the bell: this notice, in its trade.
  const asked = askedNotice(params);
  const [opened, setOpened] = useState<string | null>(null);
  if ((asked?.id ?? null) !== opened) {
    setOpened(asked?.id ?? null);
    if (asked) {
      setTrade(asked.trade);
      setChosen(asked.id);
      setRank(null);
    }
  }
  const askedId = asked?.id;
  const show = useRef(false);
  useEffect(() => {
    if (!askedId) return;
    show.current = true;
    router.replace("/admin/dce", { scroll: false });
  }, [askedId, router]);
  const shown = data.data;
  useEffect(() => {
    const card = document.getElementById("a-prendre");
    if (!show.current || !card || shown?.trade !== trade) return;
    show.current = false;
    card.scrollIntoView({ block: "start" });
  }, [askedId, shown, trade]);

  const collecting = data.data?.collecting ?? false;
  const checking =
    data.data?.uploads.some((u) => u.status === "checking") ?? false;
  const every = checking ? CHECK_MS : collecting ? REFRESH_MS : null;
  useEffect(() => {
    if (every === null) return;
    const timer = setInterval(reload, every);
    return () => clearInterval(timer);
  }, [every, reload]);

  async function run(fn: () => Promise<unknown>): Promise<boolean> {
    const done = await act.run(async () => {
      await fn();
      return true;
    });
    if (done) {
      reload();
      reloadNotifications();
    }
    return done === true;
  }

  return (
    <div className="space-y-6">
      <AdminTitle
        title="Tous les DCE"
        readOnly={false}
        subtitle="Le DCE de chaque annonce encore ouverte : le robot prend la nuit ceux qu'il peut, vous prenez les autres ici, ceux que vos clients attendent d'abord. Un DCE complet est disponible pour toutes les entreprises."
        actions={
          <Choice
            label="Période"
            options={WINDOWS}
            value={days}
            onChange={setDays}
          />
        }
      />
      <Choice
        label="Métier"
        options={TRADES}
        value={trade}
        onChange={(t) => {
          setTrade(t);
          setChosen(null);
          setRank(null);
        }}
      />
      {act.error && <Alert tone="danger">{act.error}</Alert>}
      <Loaded state={data}>
        {(d) => {
          const rows = handRows(d, chosen).filter((n) => n.id !== given?.id);
          const { current, rest } = openNotice(rows, chosen);
          const left = d.counts.manual;
          const listed = rank ? d.ranks[rank] : left;
          return (
            <div className="space-y-6">
              <div className="grid gap-3 sm:grid-cols-3">
                <Tile
                  value={left}
                  label="À prendre à la main"
                  color={left > 0 ? "amber" : "slate"}
                />
                <Tile
                  value={d.counts.robot}
                  label="En attente du robot"
                  color="blue"
                />
                <Tile
                  value={d.counts.done}
                  label={`Récupérés (${sizeLabel(d.done_bytes)})`}
                  color="green"
                />
              </div>
              <UploadsElsewhere server={d.uploads} open={current?.id ?? null} />
              <ByHand
                current={current}
                rest={rest}
                total={listed + (rows.length - d.manual.length)}
                ranks={d.ranks}
                rank={rank}
                onRank={(r) => {
                  setRank(r);
                  setChosen(null);
                }}
                note={
                  given &&
                  `Le DCE de « ${given.title} » est disponible pour vos clients (${given.files} fichier${given.files > 1 ? "s" : ""}). Voici l'annonce suivante.`
                }
                busy={act.busy}
                onChoose={(id) => {
                  setChosen(id);
                  setGiven(null);
                }}
                onStay={() => setChosen(current?.id ?? null)}
                onChanged={() => {
                  setChosen(current?.id ?? null);
                  reload();
                }}
                onFinished={(n, files) => {
                  setChosen(null);
                  setGiven({ id: n.id, title: n.title, files });
                  reload();
                  reloadNotifications();
                  document
                    .getElementById("a-prendre")
                    ?.scrollIntoView({ block: "start" });
                }}
                onRemoved={() => {
                  reload();
                  reloadNotifications();
                }}
                onSkip={(n) => {
                  setChosen(null);
                  setGiven(null);
                  void run(() =>
                    apiDone(`/admin/dce-library/${n.id}/skip`, {
                      method: "POST",
                    }),
                  );
                }}
              />
              <DceDeskCard />
              <Collected
                d={d}
                busy={act.busy}
                onDownloaded={reload}
                onOpen={(n) =>
                  act.run(async () => {
                    const { url } = await api<{ url: string }>(
                      `/admin/dce-library/${n.id}/download-url`,
                    );
                    window.location.assign(url);
                  })
                }
                onRemove={(n) => {
                  setGiven(null);
                  void run(() =>
                    apiDone(`/admin/dce-library/${n.id}`, {
                      method: "DELETE",
                    }),
                  );
                }}
              />
              <RobotCard
                d={d}
                busy={act.busy}
                onSwitch={(t, enabled) =>
                  run(() =>
                    apiDone(`/admin/dce-library/trades/${t}`, {
                      method: "PUT",
                      json: { enabled },
                    }),
                  )
                }
                onMakeRoom={() =>
                  run(() =>
                    apiDone("/admin/dce-library/make-room", { method: "POST" }),
                  )
                }
                onStart={() =>
                  run(() =>
                    api("/admin/dce-library/collect", { method: "POST" }),
                  )
                }
              />
              <OtherNotices
                d={d}
                busy={act.busy}
                onBack={(n) =>
                  run(() =>
                    apiDone(`/admin/dce-library/${n.id}`, {
                      method: "DELETE",
                    }),
                  )
                }
              />
            </div>
          );
        }}
      </Loaded>
    </div>
  );
}
