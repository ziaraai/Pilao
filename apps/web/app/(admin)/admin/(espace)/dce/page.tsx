"use client";

import { useEffect, useState } from "react";

import {
  ByHand,
  Choice,
  Collected,
  OtherNotices,
  RobotCard,
  Uploading,
} from "@/components/admin/dce-library";
import { AdminTitle, Loaded, Tile } from "@/components/admin/ui";
import { Alert } from "@/components/ui";
import { useAdminAction, useAdminApi } from "@/lib/admin-auth";
import { ApiError, api, apiDone, errorMessage } from "@/lib/api";
import {
  type Uploads,
  queue,
  sendingCount,
  sizeLabel,
} from "@/lib/dce-library";
import type {
  AdminDceLibrary,
  AdminDceNotice,
  AdminDceTrade,
} from "@/lib/types";

const TRADES: { value: AdminDceTrade; label: string }[] = [
  { value: "cleaning", label: "Nettoyage" },
  { value: "works", label: "BTP" },
  { value: "others", label: "Autres métiers" },
];
const WINDOWS = [7, 30, 90].map((d) => ({ value: d, label: `${d} jours` }));
const REFRESH_MS = 20_000; // while the robot works or a DCE is awaited

/**
 * « Tous les DCE » (ADR-063): the DCE of every open notice. The robot takes the ones it may at
 * night; the others are taken here, one after the other; everything downloads in one ZIP.
 */
export default function AdminDcePage() {
  const [trade, setTrade] = useState<AdminDceTrade>("cleaning");
  const [days, setDays] = useState(30);
  const [chosen, setChosen] = useState<string | null>(null);
  const [uploads, setUploads] = useState<Uploads>({});
  const data = useAdminApi<AdminDceLibrary>(
    `/admin/dce-library?trade=${trade}&days=${days}`,
  );
  const act = useAdminAction();
  const { reload } = data;
  const sending = sendingCount(uploads);

  const collecting = data.data?.collecting ?? false;
  useEffect(() => {
    if (!collecting) return;
    const timer = setInterval(reload, REFRESH_MS);
    return () => clearInterval(timer);
  }, [collecting, reload]);

  useEffect(() => {
    if (sending === 0) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [sending]);

  async function run(fn: () => Promise<unknown>): Promise<boolean> {
    const done = await act.run(async () => {
      await fn();
      return true;
    });
    if (done) reload();
    return done === true;
  }

  function forget(id: string) {
    setUploads((u) =>
      Object.fromEntries(Object.entries(u).filter(([key]) => key !== id)),
    );
  }

  /** Sent in the background: the next notice opens at once. */
  async function send(n: AdminDceNotice, files: File[]) {
    const line = {
      title: n.title,
      filename: files.length === 1 ? files[0].name : `${files.length} fichiers`,
    };
    setChosen(null);
    setUploads((u) => ({
      ...u,
      [n.id]: { ...line, state: "sending", error: null },
    }));
    const form = new FormData();
    for (const f of files) form.append("files", f);
    try {
      await api(`/admin/dce-library/${n.id}/file`, { method: "PUT", form });
      setUploads((u) => ({
        ...u,
        [n.id]: { ...line, state: "sent", error: null },
      }));
    } catch (err) {
      setUploads((u) => ({
        ...u,
        [n.id]: { ...line, state: "error", error: errorMessage(err) },
      }));
      if (err instanceof ApiError && err.status === 401) return; // reload says it
    }
    reload();
  }

  return (
    <div className="space-y-6">
      <AdminTitle
        title="Tous les DCE"
        readOnly={false}
        subtitle="Le DCE de chaque annonce encore ouverte : le robot prend la nuit ceux qu'il peut, vous prenez les autres ici, et vous téléchargez le tout."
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
        }}
      />
      {act.error && <Alert tone="danger">{act.error}</Alert>}
      <Loaded state={data}>
        {(d) => {
          const { current, rest } = queue(d.manual, uploads, chosen);
          const left =
            d.counts.manual -
            d.manual.filter(
              (n) => uploads[n.id] && uploads[n.id].state !== "error",
            ).length;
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
              <Uploading uploads={uploads} onForget={forget} />
              <ByHand
                current={current}
                rest={rest}
                total={left}
                refused={current ? uploads[current.id]?.error : undefined}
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
