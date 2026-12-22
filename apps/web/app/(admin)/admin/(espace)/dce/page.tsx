"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import {
  ByHand,
  Choice,
  Collected,
  OtherNotices,
  RobotCard,
  Uploading,
} from "@/components/admin/dce-library";
import { AdminTitle, Loaded, Tile } from "@/components/admin/ui";
import { Alert, Loading } from "@/components/ui";
import { useAdmin, useAdminAction, useAdminApi } from "@/lib/admin-auth";
import { ApiError, api, apiDone, errorMessage } from "@/lib/api";
import { sendInParts } from "@/lib/big-upload";
import {
  TRADES,
  type Upload,
  type Uploads,
  allUploads,
  askedNotice,
  handRows,
  queue,
  sendingCount,
  sizeLabel,
} from "@/lib/dce-library";
import { useLeaveWarning } from "@/lib/hooks";
import type {
  AdminDceLibrary,
  AdminDceNotice,
  AdminDceRank,
  AdminDceTrade,
} from "@/lib/types";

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
  const [uploads, setUploads] = useState<Uploads>({});
  const data = useAdminApi<AdminDceLibrary>(
    `/admin/dce-library?trade=${trade}&days=${days}${rank ? `&rank=${rank}` : ""}`,
  );
  const act = useAdminAction();
  const { reload } = data;
  const read = useRef(data.data);
  useEffect(() => {
    read.current = data.data;
  }, [data.data]);
  const all = allUploads(uploads, data.data);

  // From the bell: this notice, in its trade. The page stays mounted: a DCE being sent goes on.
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
  const checking = Object.values(all).filter(
    (u) => u.state === "checking",
  ).length;
  const every = checking > 0 ? CHECK_MS : collecting ? REFRESH_MS : null;
  useEffect(() => {
    if (every === null) return;
    const timer = setInterval(reload, every);
    return () => clearInterval(timer);
  }, [every, reload]);
  useEffect(() => {
    reloadNotifications(); // a DCE checked: the client who waited for it leaves the bell
  }, [checking, reloadNotifications]);
  useLeaveWarning(sendingCount(uploads) > 0);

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

  function forget(id: string) {
    const uploadId = all[id]?.uploadId;
    setUploads((u) =>
      Object.fromEntries(Object.entries(u).filter(([key]) => key !== id)),
    );
    if (uploadId && all[id].state === "error")
      void run(() =>
        apiDone(`/admin/dce-library/uploads/${uploadId}`, { method: "DELETE" }),
      );
  }

  /** Sent in the background, in small parts (ADR-065): the next notice opens at once. */
  async function send(n: AdminDceNotice, files: File[]) {
    const line = {
      title: n.title,
      filename: files.length === 1 ? files[0].name : `${files.length} fichiers`,
    };
    const put = (now: Omit<Upload, "title" | "filename">) =>
      setUploads((u) => ({ ...u, [n.id]: { ...line, ...now } }));
    setChosen(null);
    try {
      await sendInParts({
        start: `/admin/dce-library/${n.id}/uploads`,
        root: "/admin/dce-library/uploads",
        files,
        onProgress: (progress) =>
          put({ state: "sending", error: null, progress }),
      });
      put({ state: "checking", error: null, before: read.current });
    } catch (err) {
      put({ state: "error", error: errorMessage(err) });
      if (err instanceof ApiError && err.status === 401) return; // reload says it
    }
    reload();
    reloadNotifications();
  }

  return (
    <div className="space-y-6">
      <AdminTitle
        title="Tous les DCE"
        readOnly={false}
        subtitle="Le DCE de chaque annonce encore ouverte : le robot prend la nuit ceux qu'il peut, vous prenez les autres ici, ceux que vos clients attendent d'abord. Chaque DCE est aussitôt disponible pour toutes les entreprises."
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
          const rows = handRows(d, chosen);
          const { current, rest } = queue(rows, all, chosen);
          const sent = d.manual.filter(
            (n) => all[n.id] && all[n.id].state !== "error",
          ).length;
          const left = d.counts.manual - sent;
          const listed = (rank ? d.ranks[rank] : d.counts.manual) - sent;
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
              <Uploading uploads={all} onForget={forget} />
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
                refused={current ? all[current.id]?.error : undefined}
                busy={act.busy}
                onChoose={setChosen}
                onFiles={send}
                onSkip={(n) => {
                  forget(n.id);
                  setChosen(null);
                  void run(() =>
                    apiDone(`/admin/dce-library/${n.id}/skip`, {
                      method: "POST",
                    }),
                  );
                }}
              />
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
                  forget(n.id);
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
