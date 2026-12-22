"use client";

import { useState } from "react";

import { CELL, HEAD, NUM } from "@/components/admin/ui";
import { OnItsWay } from "@/components/sending";
import { UploadButton } from "@/components/upload";
import {
  Alert,
  Badge,
  Button,
  Card,
  Spinner,
  tableHead,
  tableRow,
} from "@/components/ui";
import { API_URL } from "@/lib/api";
import { sendingLabel } from "@/lib/big-upload";
import {
  RANKS,
  type Uploads,
  archivePath,
  deadlineLabel,
  downloadText,
  reasonOf,
  sizeLabel,
} from "@/lib/dce-library";
import { formatDateTimeShort } from "@/lib/format";
import type { Tone } from "@/lib/labels";
import type {
  AdminDceLibrary,
  AdminDceNotice,
  AdminDceRank,
  AdminDceTrade,
} from "@/lib/types";

const ACCEPT =
  ".zip,.pdf,.docx,.doc,.odt,.xlsx,.xls,.ods,.7z,.rar,.png,.jpg,.jpeg,.dwg,.dxf";
const LINK =
  "inline-flex items-center justify-center rounded-md px-3.5 py-2 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2";
const PRIMARY = `${LINK} bg-brand-navy text-white hover:bg-[#0a2a63] focus-visible:outline-brand-navy`;
const SECONDARY = `${LINK} bg-white text-brand-navy ring-1 ring-inset ring-slate-400 hover:bg-slate-50`;

/** A few buttons, one pressed: the trade, the period. */
export function Choice<T extends string | number>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="inline-flex overflow-hidden rounded-md ring-1 ring-inset ring-slate-400"
    >
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
          className={`px-3 py-1.5 text-sm font-semibold ${o.value === value ? "bg-brand-navy text-white" : "bg-white text-brand-navy hover:bg-slate-50"}`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

const RANK_TONE: Record<AdminDceRank, Tone> = {
  urgent: "danger",
  asked: "warning",
  proposed: "info",
  later: "neutral",
  late: "neutral",
};

/** « Dans 2 dossiers clients »: why this notice comes where it does (ADR-064). */
function Reason({ n }: { n: AdminDceNotice }) {
  const reason = reasonOf(n);
  return reason ? <Badge tone={RANK_TONE[n.rank]}>{reason}</Badge> : null;
}

/** The order to work them, and a button to see one rank only. */
function Ranks({
  ranks,
  value,
  onChange,
}: {
  ranks: AdminDceLibrary["ranks"];
  value: AdminDceRank | null;
  onChange: (rank: AdminDceRank | null) => void;
}) {
  const all = RANKS.reduce((sum, r) => sum + ranks[r.value], 0);
  const options: { value: AdminDceRank | null; label: string; n: number }[] = [
    { value: null, label: "Tout", n: all },
    ...RANKS.map((r) => ({ ...r, n: ranks[r.value] })),
  ];
  return (
    <div
      role="group"
      aria-label="Ordre de travail"
      className="flex flex-wrap gap-2 border-b border-slate-200 px-5 py-3"
    >
      {options.map((o) => (
        <button
          key={o.label}
          type="button"
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
          className={`rounded-full px-3 py-1 text-sm font-semibold ring-1 ring-inset ${
            o.value === value
              ? "bg-brand-navy text-white ring-brand-navy"
              : o.value === "urgent" && o.n > 0
                ? "bg-red-50 text-red-800 ring-red-300 hover:bg-red-100"
                : "bg-white text-brand-navy ring-slate-400 hover:bg-slate-50"
          }`}
        >
          {o.label} ({o.n})
        </button>
      ))}
    </div>
  );
}

function Deadline({ iso }: { iso: string | null }) {
  const { text, urgent } = deadlineLabel(iso, new Date());
  return (
    <span className={urgent ? "font-semibold text-red-700" : undefined}>
      {text}
    </span>
  );
}

/** What is being sent, what the server checks, and what it refused. */
export function Uploading({
  uploads,
  onForget,
}: {
  uploads: Uploads;
  onForget: (id: string) => void;
}) {
  return (
    <div aria-live="polite" className="space-y-2 empty:hidden">
      {Object.entries(uploads).map(([id, u]) =>
        u.state !== "error" ? (
          <OnItsWay key={id} progress={u.progress}>
            {u.progress ? (
              <>
                Envoi de <strong>{u.filename}</strong> pour « {u.title} » :{" "}
                <span aria-hidden>{sendingLabel(u.progress)}</span>. Vous pouvez
                continuer, sans fermer cette page.
              </>
            ) : (
              <>
                <strong>{u.filename}</strong> pour « {u.title} » est arrivé :
                vérification en cours. Vous pouvez continuer ou fermer la page.
              </>
            )}
          </OnItsWay>
        ) : (
          <Alert key={id} tone="danger">
            <span className="font-semibold">{u.title}</span> : {u.error}{" "}
            <button
              type="button"
              className="font-semibold underline"
              onClick={() => onForget(id)}
            >
              Fermer
            </button>
          </Alert>
        ),
      )}
    </div>
  );
}

function CopyReference({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <code className="rounded bg-slate-100 px-2 py-0.5 font-mono text-sm break-all select-all">
        {value}
      </code>
      <Button
        type="button"
        variant="ghost"
        className="px-2 py-1 text-xs"
        aria-label={`Copier la référence ${value}`}
        onClick={() =>
          navigator.clipboard
            ?.writeText(value)
            .then(() => setCopied(true))
            .catch(() => setCopied(false))
        }
      >
        {copied ? "Copiée" : "Copier"}
      </Button>
    </span>
  );
}

/** The queue: one notice open, its page, its file; then the next one. */
export function ByHand({
  current,
  rest,
  total,
  ranks,
  rank,
  onRank,
  refused,
  busy,
  onChoose,
  onFiles,
  onSkip,
}: {
  current: AdminDceNotice | null;
  rest: AdminDceNotice[];
  total: number;
  ranks: AdminDceLibrary["ranks"];
  rank: AdminDceRank | null;
  onRank: (rank: AdminDceRank | null) => void;
  refused: string | null | undefined;
  busy: boolean;
  onChoose: (id: string) => void;
  onFiles: (n: AdminDceNotice, files: File[]) => void;
  onSkip: (n: AdminDceNotice) => void;
}) {
  return (
    <Card title="À prendre à la main" color="amber" id="a-prendre" flush>
      <Ranks ranks={ranks} value={rank} onChange={onRank} />
      {current === null ? (
        <p className="px-5 py-4 text-sm text-slate-600">
          {rank === null
            ? "Rien à prendre à la main sur cette période."
            : "Aucune annonce dans cette catégorie."}
        </p>
      ) : (
        <>
          <div className="grid gap-5 p-5 lg:grid-cols-2">
            <div className="min-w-0 space-y-3">
              <Reason n={current} />
              <h3 className="text-base font-bold break-words text-brand-navy">
                {current.title}
              </h3>
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
                <dt className="text-slate-500">Acheteur</dt>
                <dd className="min-w-0 break-words">
                  {current.buyer_name ?? "—"}
                </dd>
                <dt className="text-slate-500">Référence</dt>
                <dd className="min-w-0">
                  {current.reference ? (
                    <CopyReference key={current.id} value={current.reference} />
                  ) : (
                    "—"
                  )}
                </dd>
                <dt className="text-slate-500">Date limite</dt>
                <dd>
                  <Deadline iso={current.deadline_at} />
                </dd>
                <dt className="text-slate-500">Site</dt>
                <dd className="min-w-0 break-words">{current.site}</dd>
              </dl>
              {current.message && (
                <p className="text-sm text-amber-900">
                  Le robot : {current.message}
                </p>
              )}
              <div className="flex flex-wrap gap-2">
                {current.page_url && (
                  <a
                    className={PRIMARY}
                    href={current.page_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Ouvrir la page
                  </a>
                )}
                {current.notice_url && (
                  <a
                    className={current.page_url ? SECONDARY : PRIMARY}
                    href={current.notice_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Voir l&apos;annonce
                  </a>
                )}
                <Button
                  type="button"
                  variant="ghost"
                  disabled={busy}
                  onClick={() => onSkip(current)}
                >
                  Passer cette annonce
                </Button>
              </div>
            </div>
            <div className="min-w-0 space-y-3">
              <ol className="space-y-1 text-sm text-slate-700">
                {current.guide.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ol>
              <UploadButton
                key={current.id}
                id="dce-file"
                label="Enregistrer"
                accept={ACCEPT}
                multiple
                immediate
                compact
                title="Glissez le DCE ici"
                hint="Jusqu'à 1 Go, plans compris. Il part aussitôt, l'annonce suivante s'ouvre."
                onFiles={(files) => onFiles(current, files)}
              />
              {refused && (
                <p className="text-sm text-red-700">
                  Dernier envoi refusé : {refused}
                </p>
              )}
            </div>
          </div>
          {rest.length > 0 && (
            <NoticeTable
              caption="Les suivantes"
              rows={rest}
              more={total - 1 - rest.length}
              action={(n) => (
                <Button
                  type="button"
                  variant="secondary"
                  className="px-2.5 py-1 text-xs"
                  aria-label={`Prendre « ${n.title} »`}
                  onClick={() => {
                    onChoose(n.id);
                    document
                      .getElementById("a-prendre")
                      ?.scrollIntoView({ block: "start" });
                  }}
                >
                  Prendre
                </Button>
              )}
            />
          )}
        </>
      )}
    </Card>
  );
}

function NoticeTable({
  caption,
  rows,
  more,
  action,
}: {
  caption: string;
  rows: AdminDceNotice[];
  more: number;
  action?: (n: AdminDceNotice) => React.ReactNode;
}) {
  return (
    <div className="relative overflow-x-auto border-t border-slate-200">
      <table className="w-full text-sm">
        <caption className="px-5 py-2 text-left text-xs font-semibold text-slate-600">
          {caption}
        </caption>
        <thead>
          <tr className={tableHead}>
            <th className={HEAD}>Annonce</th>
            <th className={HEAD}>Date limite</th>
            <th className={HEAD}>Site</th>
            {action && (
              <th className={HEAD}>
                <span className="sr-only">Action</span>
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((n) => (
            <tr key={n.id} className={tableRow}>
              <td className={`${CELL} min-w-56`}>
                <NoticeName n={n} />
                <span className="mt-1 block empty:hidden">
                  <Reason n={n} />
                </span>
              </td>
              <td className={`${CELL} whitespace-nowrap`}>
                <Deadline iso={n.deadline_at} />
              </td>
              <td className={CELL}>{n.site}</td>
              {action && <td className={`${CELL} text-right`}>{action(n)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
      <More n={more} />
    </div>
  );
}

function NoticeName({ n }: { n: AdminDceNotice }) {
  return (
    <>
      <span className="font-medium">{n.title}</span>
      <span className="block text-xs text-slate-500">
        {n.buyer_name ?? "Acheteur inconnu"}
      </span>
      {n.message && (
        <span className="block text-xs text-amber-900">{n.message}</span>
      )}
    </>
  );
}

function More({ n }: { n: number }) {
  if (n <= 0) return null;
  return (
    <p className="px-5 py-3 text-xs text-slate-600">
      Et {n} autre{n > 1 ? "s" : ""} : la liste complète est dans le ZIP.
    </p>
  );
}

/** What is kept, and « Tout télécharger ». */
export function Collected({
  d,
  busy,
  onDownloaded,
  onOpen,
  onRemove,
}: {
  d: AdminDceLibrary;
  busy: boolean;
  onDownloaded: () => void;
  onOpen: (n: AdminDceNotice) => void;
  onRemove: (n: AdminDceNotice) => void;
}) {
  const [onlyNew, setOnlyNew] = useState(true);
  return (
    <Card
      title="Récupérés"
      color="green"
      id="recuperes"
      flush
      actions={
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4"
              checked={onlyNew}
              onChange={(e) => setOnlyNew(e.target.checked)}
            />
            Seulement les nouveaux ({d.new})
          </label>
          <a
            className={PRIMARY}
            href={`${API_URL}${archivePath(d.trade, d.days, onlyNew)}`}
            onClick={() => window.setTimeout(onDownloaded, 5000)}
          >
            {downloadText(d.counts.done, d.new, onlyNew)}
          </a>
        </div>
      }
    >
      {d.done.length === 0 ? (
        <p className="px-5 py-4 text-sm text-slate-600">
          Aucun DCE pour le moment. Le ZIP contient toujours la liste Excel des
          annonces.
        </p>
      ) : (
        <div className="relative overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className={tableHead}>
                <th className={HEAD}>Annonce</th>
                <th className={HEAD}>Date limite</th>
                <th className={HEAD}>Récupéré</th>
                <th className={`${NUM} font-semibold`}>Taille</th>
                <th className={HEAD}>
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {d.done.map((n) => (
                <tr key={n.id} className={tableRow}>
                  <td className={`${CELL} min-w-56`}>
                    <NoticeName n={n} />
                  </td>
                  <td className={`${CELL} whitespace-nowrap`}>
                    <Deadline iso={n.deadline_at} />
                  </td>
                  <td className={CELL}>
                    <span className="flex flex-wrap items-center gap-1.5 whitespace-nowrap">
                      {formatDateTimeShort(n.fetched_at)}
                      <Badge tone={n.origin === "robot" ? "ok" : "neutral"}>
                        {n.origin === "robot" ? "Robot" : "À la main"}
                      </Badge>
                      {!n.downloaded && <Badge tone="info">Nouveau</Badge>}
                    </span>
                  </td>
                  <td className={NUM}>{sizeLabel(n.size_bytes ?? 0)}</td>
                  <td className={`${CELL} text-right whitespace-nowrap`}>
                    <Button
                      type="button"
                      variant="secondary"
                      className="px-2.5 py-1 text-xs"
                      disabled={busy}
                      aria-label={`Télécharger le DCE de « ${n.title} »`}
                      onClick={() => onOpen(n)}
                    >
                      Télécharger
                    </Button>{" "}
                    <Button
                      type="button"
                      variant="ghost"
                      className="px-2.5 py-1 text-xs"
                      disabled={busy}
                      aria-label={`Retirer le DCE de « ${n.title} »`}
                      onClick={() => {
                        if (
                          window.confirm(
                            "Retirer ce DCE ? Le fichier est effacé et l'annonce revient dans la liste. Il reste dans les dossiers clients où il est déjà.",
                          )
                        )
                          onRemove(n);
                      }}
                    >
                      Retirer
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <More n={d.counts.done - d.done.length} />
        </div>
      )}
    </Card>
  );
}

/** Which trades the robot takes at night, and « Lancer le robot maintenant ». */
export function RobotCard({
  d,
  busy,
  onSwitch,
  onStart,
  onMakeRoom,
}: {
  d: AdminDceLibrary;
  busy: boolean;
  onSwitch: (trade: AdminDceTrade, enabled: boolean) => void;
  onStart: () => void;
  onMakeRoom: () => void;
}) {
  return (
    <Card title="Le robot" color="sky">
      {d.full && (
        <div className="mb-4 space-y-2 rounded-md bg-amber-50 px-4 py-3 text-sm text-amber-900 ring-1 ring-inset ring-amber-200">
          <p>
            Plus assez de place pour les DCE sur le serveur : le robot attend.{" "}
            {d.removable > 0
              ? "Vous pouvez effacer du serveur ceux que vous avez déjà téléchargés."
              : "Téléchargez les DCE : vous pourrez ensuite les effacer du serveur."}
          </p>
          {d.removable > 0 && (
            <Button
              type="button"
              variant="secondary"
              disabled={busy}
              onClick={() => {
                if (
                  window.confirm(
                    `Effacer du serveur ${d.removable} DCE déjà téléchargé${d.removable > 1 ? "s" : ""}, tous métiers ? Ils ne seront plus proposés aux entreprises (ceux déjà dans leurs dossiers y restent). Gardez bien vos ZIP.`,
                  )
                )
                  onMakeRoom();
              }}
            >
              Libérer la place ({d.removable})
            </Button>
          )}
        </div>
      )}
      {!d.robot_enabled ? (
        <p className="text-sm text-slate-700">
          Le robot est arrêté pour toute la plateforme (Réglages, « Robot de
          récupération des DCE »). Toutes les annonces sont à prendre à la main.
        </p>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-2">
            <p className="text-sm text-slate-700">
              Chaque soir, il prend les DCE de PLACE et des sites Atexo connus,
              un par un, sans compte. Les sites qui demandent un code restent à
              la main.
            </p>
            <div
              role="group"
              aria-label="Le robot prend"
              className="flex flex-wrap gap-x-5 gap-y-2"
            >
              {d.trades.map((t) => (
                <label
                  key={t.trade}
                  className="flex items-center gap-2 text-sm font-medium"
                >
                  <input
                    type="checkbox"
                    className="h-4 w-4"
                    checked={t.enabled}
                    disabled={busy}
                    onChange={(e) => onSwitch(t.trade, e.target.checked)}
                  />
                  {t.label}
                </label>
              ))}
            </div>
          </div>
          {d.collecting ? (
            <p
              role="status"
              className="flex items-center gap-2 text-sm font-semibold text-sky-900"
            >
              <Spinner /> Le robot travaille
            </p>
          ) : (
            <Button
              type="button"
              variant="secondary"
              disabled={busy || d.full}
              onClick={onStart}
            >
              Lancer le robot maintenant
            </Button>
          )}
        </div>
      )}
    </Card>
  );
}

/** What waits for the robot, and what was set aside: folded. */
export function OtherNotices({
  d,
  busy,
  onBack,
}: {
  d: AdminDceLibrary;
  busy: boolean;
  onBack: (n: AdminDceNotice) => void;
}) {
  return (
    <div className="space-y-3">
      {d.counts.robot > 0 && (
        <Folded title={`En attente du robot (${d.counts.robot})`}>
          <NoticeTable
            caption="Le robot les prend ce soir, dans cet ordre."
            rows={d.robot}
            more={d.counts.robot - d.robot.length}
          />
        </Folded>
      )}
      {d.counts.skipped > 0 && (
        <Folded title={`Passées (${d.counts.skipped})`}>
          <NoticeTable
            caption="Ni le robot ni la liste ne les proposent plus."
            rows={d.skipped}
            more={d.counts.skipped - d.skipped.length}
            action={(n) => (
              <Button
                type="button"
                variant="secondary"
                className="px-2.5 py-1 text-xs"
                disabled={busy}
                aria-label={`Remettre « ${n.title} » dans la liste`}
                onClick={() => onBack(n)}
              >
                Remettre dans la liste
              </Button>
            )}
          />
        </Folded>
      )}
    </div>
  );
}

function Folded({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <details className="overflow-hidden rounded-lg border border-slate-300 bg-white shadow-sm">
      <summary className="cursor-pointer bg-slate-100 px-5 py-3 text-sm font-bold text-slate-800">
        {title}
      </summary>
      {children}
    </details>
  );
}
