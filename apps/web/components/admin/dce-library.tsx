"use client";

import Link from "next/link";
import { type ReactNode, useState } from "react";

import { NoticeDce } from "@/components/admin/dce-files";
import { CELL, HEAD, NUM } from "@/components/admin/ui";
import { useQuestion } from "@/components/dialog";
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
import {
  RANKS,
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

const LINK =
  "inline-flex items-center justify-center rounded-md font-semibold focus-visible:outline-2 focus-visible:outline-offset-2";
const SIZE = "px-3.5 py-2 text-sm";
const PRIMARY = `${LINK} ${SIZE} bg-brand-navy text-white hover:bg-[#0a2a63] focus-visible:outline-brand-navy`;
const PLAIN =
  "bg-white text-brand-navy ring-1 ring-inset ring-slate-400 hover:bg-slate-50";
const SECONDARY = `${LINK} ${SIZE} ${PLAIN}`;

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

/** What to know of a notice to take its DCE: who buys, its reference, the page to open. */
export function NoticeCard({
  n,
  onLeave,
  children,
}: {
  n: AdminDceNotice;
  /** Its page opened in another tab, to take its files. */
  onLeave?: () => void;
  /** More buttons. */
  children?: ReactNode;
}) {
  return (
    <>
      <Reason n={n} />
      <h3 className="text-base font-bold break-words text-brand-navy">
        {n.title}
      </h3>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
        <dt className="text-slate-500">Acheteur</dt>
        <dd className="min-w-0 break-words">{n.buyer_name ?? "—"}</dd>
        <dt className="text-slate-500">Référence</dt>
        <dd className="min-w-0">
          {n.reference ? <CopyReference key={n.id} value={n.reference} /> : "—"}
        </dd>
        <dt className="text-slate-500">Date limite</dt>
        <dd>
          <Deadline iso={n.deadline_at} />
        </dd>
        <dt className="text-slate-500">Site</dt>
        <dd className="min-w-0 break-words">{n.site}</dd>
      </dl>
      {n.message && (
        <p className="text-sm text-amber-900">Le robot : {n.message}</p>
      )}
      <div className="flex flex-wrap gap-2">
        {n.page_url && (
          <a
            className={PRIMARY}
            href={n.page_url}
            target="_blank"
            rel="noreferrer"
            onClick={onLeave}
          >
            Ouvrir la page
          </a>
        )}
        {n.notice_url && (
          <a
            className={n.page_url ? SECONDARY : PRIMARY}
            href={n.notice_url}
            target="_blank"
            rel="noreferrer"
            onClick={onLeave}
          >
            Voir l&apos;annonce
          </a>
        )}
        {children}
      </div>
    </>
  );
}

/** The queue: one notice open, its page, its files; the next one when its DCE is complete. */
export function ByHand({
  current,
  rest,
  total,
  ranks,
  rank,
  onRank,
  note,
  busy,
  onChoose,
  onStay,
  onChanged,
  onFinished,
  onRemoved,
  onSkip,
}: {
  current: AdminDceNotice | null;
  rest: AdminDceNotice[];
  total: number;
  ranks: AdminDceLibrary["ranks"];
  rank: AdminDceRank | null;
  onRank: (rank: AdminDceRank | null) => void;
  /** What has just been given to the companies. */
  note: string | null;
  busy: boolean;
  onChoose: (id: string) => void;
  /** This notice stays the one open, whatever moves in the list: its files are coming. */
  onStay: () => void;
  onChanged: () => void;
  onFinished: (n: AdminDceNotice, files: number) => void;
  onRemoved: () => void;
  onSkip: (n: AdminDceNotice) => void;
}) {
  return (
    <Card title="À prendre à la main" color="amber" id="a-prendre" flush>
      <Ranks ranks={ranks} value={rank} onChange={onRank} />
      {note && (
        <div className="px-5 pt-4">
          <Alert tone="ok">{note}</Alert>
        </div>
      )}
      {current === null ? (
        <p className="px-5 py-4 text-sm text-slate-600">
          {rank === null
            ? "Rien à prendre à la main sur cette période."
            : "Aucune annonce dans cette catégorie."}
        </p>
      ) : (
        <>
          <NoticeDce
            key={current.id}
            notice={current}
            onChanged={onChanged}
            onFinished={(files) => onFinished(current, files)}
            onRemoved={onRemoved}
          >
            <NoticeCard n={current} onLeave={onStay}>
              {!current.started && (
                <Button
                  type="button"
                  variant="ghost"
                  disabled={busy}
                  onClick={() => onSkip(current)}
                >
                  Passer cette annonce
                </Button>
              )}
            </NoticeCard>
          </NoticeDce>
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
                  {n.started ? "Reprendre" : "Prendre"}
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
  action?: (n: AdminDceNotice) => ReactNode;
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
                <span className="mt-1 flex flex-wrap gap-1.5 empty:hidden">
                  {n.started && (
                    <Badge tone="info">
                      Commencé, {n.files} fichier{n.files > 1 ? "s" : ""}
                    </Badge>
                  )}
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
  const [ask, question] = useQuestion();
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
                <th className={`${NUM} font-semibold`}>Fichiers</th>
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
                  <td className={NUM}>{n.files}</td>
                  <td className={NUM}>{sizeLabel(n.size_bytes ?? 0)}</td>
                  <td className={`${CELL} text-right whitespace-nowrap`}>
                    <Link
                      className={`${LINK} ${PLAIN} px-2.5 py-1 text-xs`}
                      aria-label={`Voir les fichiers de « ${n.title} »`}
                      href={`/admin/dce/${n.id}`}
                    >
                      Voir les fichiers
                    </Link>{" "}
                    <Button
                      type="button"
                      variant="ghost"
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
                      onClick={() =>
                        ask({
                          title: "Retirer ce DCE ?",
                          confirmLabel: "Retirer le DCE",
                          text: "Le fichier est effacé et l'annonce revient dans la liste. Il reste dans les dossiers clients où il est déjà.",
                          onConfirm: () => onRemove(n),
                        })
                      }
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
      {question}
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
  const [ask, question] = useQuestion();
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
              onClick={() =>
                ask({
                  title: `Effacer du serveur ${d.removable} DCE déjà téléchargé${d.removable > 1 ? "s" : ""} ?`,
                  confirmLabel: "Effacer du serveur",
                  text: "Tous métiers. Ils ne seront plus proposés aux entreprises (ceux déjà dans leurs dossiers y restent). Gardez bien vos ZIP.",
                  onConfirm: onMakeRoom,
                })
              }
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
      {question}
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

function Folded({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details className="overflow-hidden rounded-lg border border-slate-300 bg-white shadow-sm">
      <summary className="cursor-pointer bg-slate-100 px-5 py-3 text-sm font-bold text-slate-800">
        {title}
      </summary>
      {children}
    </details>
  );
}
