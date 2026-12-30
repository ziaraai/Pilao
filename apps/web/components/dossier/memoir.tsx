"use client";

import { useSearchParams } from "next/navigation";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { CalmRow } from "@/components/dossier/calm-row";
import { ChapterRow } from "@/components/dossier/chapter";
import { ConformityRowCard } from "@/components/dossier/conformity";
import {
  OUTLINE_SOURCE,
  OutlineEditor,
  ReferencesList,
  referencesLine,
} from "@/components/dossier/memoir-plan";
import { NoticedRow, ReviewRow } from "@/components/dossier/review";
import { SourceViewer } from "@/components/dossier/source";
import { useQuestion } from "@/components/dialog";
import type { Notify } from "@/components/notice";
import { PaidButton } from "@/components/paid-button";
import { type MenuItem, RowMenu } from "@/components/row-menu";
import { Alert, Button, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import { useMe } from "@/lib/auth";
import {
  memoirLine,
  nextToRead,
  numbered,
  pointedChapter,
  pointsLeft,
  stateOf,
} from "@/lib/chapters";
import { leaveDesk, putDesk } from "@/lib/desk";
import { formatDate } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { assisted } from "@/lib/modules";
import type { Analysis, Memoir, MemoirVersion, ToFillTable } from "@/lib/types";

/** Chapters are drafted by background jobs, then the matrix: poll until both are done. */
const working = (m: Memoir) =>
  m.status === "generating" ||
  m.conformity_status === "pending" ||
  m.review_status === "pending" ||
  m.sections.some((s) => s.comments.some((c) => c.status === "working"));

const plural = (n: number, one: string, many: string) =>
  `${n} ${n > 1 ? many : one}`;

/**
 * The step « Mémoire » (ADR-106): one line on what is left to see, then the chapters, closed.
 * One opens at a time, and what the memoir asks is under the passage that asks it.
 */
export function MemoirSection({
  bidId,
  active,
  toFill,
  onFill,
  onExport,
  onChanged,
  notify,
}: {
  bidId: string;
  /** The step is on the screen: the assistant beside follows it. */
  active: boolean;
  /** What the step « À remplir » still asks (ADR-100). */
  toFill: number;
  onFill: () => void;
  onExport: () => void;
  /** The drafting ended: the dossier's progress is read again. */
  onChanged: () => void;
  notify: Notify;
}) {
  const [selected, setSelected] = useState<string | null>(null); // null: the latest version
  const memoir = useApi<Memoir>(
    selected ? `/memoirs/${selected}` : `/bids/${bidId}/memoir`,
    working,
  );
  const versions = useApi<MemoirVersion[]>(`/bids/${bidId}/memoirs`);
  const analysis = useApi<Analysis>(`/bids/${bidId}/analysis`);
  const create = useAction();
  const [ask, question] = useQuestion();
  const [listed, setListed] = useState(false);
  // the drafting ends in the background: what it still asks is read again, once
  const drafting = memoir.data?.status === "generating";
  const wasDrafting = useRef(false);
  const ended = useRef(() => {});
  useEffect(() => {
    ended.current = () => {
      onChanged();
      versions.reload();
    };
  });
  useEffect(() => {
    if (wasDrafting.current && !drafting) ended.current();
    wasDrafting.current = drafting;
  }, [drafting]);

  // nothing written yet: there is nothing to speak of beside it
  const drafted = !!memoir.data && memoir.data.status !== "draft";
  useEffect(() => {
    if (active && !drafted) leaveDesk();
  }, [active, drafted]);

  function update(m: Memoir) {
    memoir.setData(m);
    if (working(m)) memoir.reload(); // restarts the polling
  }

  async function prepare() {
    const m = await api<Memoir>(`/bids/${bidId}/memoir`, { method: "POST" });
    setSelected(null);
    memoir.setData(m);
    versions.reload();
  }

  if (!memoir.data) {
    if (memoir.loading) return <Loading />;
    const ready = analysis.data?.status === "ready";
    return (
      <div className="space-y-5">
        <Head title="Mémoire technique" />
        <Band
          title="Tout commence par le plan"
          text={
            ready
              ? "Pilao reprend celui que demande l'acheteur, sinon celui de votre mémoire modèle. Vous pourrez le changer."
              : "Il se prépare quand l'analyse du DCE est prête."
          }
        >
          <Button
            variant="bright"
            busy={create.busy}
            disabled={!ready}
            onClick={() => void create.run(prepare)}
          >
            Préparer le plan du mémoire
          </Button>
        </Band>
        {create.error && <Alert tone="danger">{create.error}</Alert>}
      </div>
    );
  }

  const m = memoir.data;
  const all = versions.data ?? [];
  const latest = all[0]?.id;
  // the memoir in use: the last one drafted, even when a new plan waits
  const current = all.find((v) => v.drafted > 0)?.id ?? latest;
  const old = selected !== null && selected !== current;
  const show = (id: string) => {
    setSelected(id === latest ? null : id);
    setListed(false);
  };
  const others: MenuItem[] =
    all.length > 1
      ? [
          {
            label: "Anciennes versions",
            icon: "history",
            onSelect: () => setListed(true),
          },
        ]
      : [];
  const refs =
    analysis.data?.requirements.map((r) => ({ ref: r.ref, text: r.text })) ??
    [];
  const above = (
    <>
      {listed && (
        <Versions
          versions={all}
          shown={m.id}
          current={current}
          onShow={show}
          onClose={() => setListed(false)}
        />
      )}
      {old ? (
        <Aside
          text={`Version ${m.version}, du ${formatDate(m.created_at)}. Elle se lit, elle ne se change plus.`}
          button="Revenir à la version en cours"
          onClick={() => setSelected(null)}
        />
      ) : (
        selected !== null && (
          <Aside
            text="Un nouveau plan est prêt."
            button="Voir le nouveau plan"
            onClick={() => setSelected(null)}
          />
        )
      )}
      {m.status === "draft" && current && current !== m.id && (
        <Aside
          text="Votre mémoire déjà rédigé est toujours là."
          button="Le revoir"
          onClick={() => show(current)}
        />
      )}
    </>
  );
  return (
    <>
      {m.status === "draft" ? (
        <Plan
          key={`${m.id}:${m.sections.map((s) => s.id).join(",")}`}
          memoir={m}
          allRefs={refs}
          toFill={toFill}
          menu={others}
          above={above}
          onFill={onFill}
          onChange={update}
        />
      ) : (
        <Written
          key={m.id}
          bidId={bidId}
          memoir={m}
          allRefs={refs}
          active={active}
          readOnly={old}
          menu={(more) => [
            ...more,
            ...others,
            ...(old
              ? []
              : [
                  {
                    label: "Tout rédiger de nouveau",
                    icon: "compose",
                    onSelect: () =>
                      ask({
                        title: "Tout rédiger de nouveau ?",
                        text: "Vous repartez du plan, que vous pouvez changer. Le mémoire d'aujourd'hui, avec vos corrections, reste dans les anciennes versions.",
                        confirmLabel: "Repartir du plan",
                        onConfirm: prepare,
                      }),
                  } satisfies MenuItem,
                ]),
          ]}
          above={above}
          onChange={update}
          onRefresh={memoir.reload}
          onExport={onExport}
          notify={notify}
        />
      )}
      {question}
    </>
  );
}

// ---------- pieces of the page -----------------------------------------------------------

function Head({
  title,
  text,
  menu = [],
}: {
  title: string;
  text?: string;
  menu?: MenuItem[];
}) {
  return (
    <div className="flex items-start gap-3">
      <div className="min-w-0 flex-1">
        <h2 className="text-2xl leading-tight font-bold tracking-tight text-balance text-brand-navy @2xl/page:text-3xl">
          {title}
        </h2>
        {text && <p className="mt-1 text-slate-600">{text}</p>}
      </div>
      {menu.length > 0 && (
        <RowMenu label="Actions sur le mémoire" items={menu} />
      )}
    </div>
  );
}

/** The one thing to do now, said once. */
function Band({
  title,
  text,
  done = false,
  children,
}: {
  title: string;
  text?: string;
  done?: boolean;
  children?: ReactNode;
}) {
  return (
    <div
      className={`flex flex-wrap items-center gap-x-5 gap-y-3 rounded-2xl px-5 py-4 ${done ? "bg-brand-green text-brand-navy" : "bg-brand-navy text-white"}`}
    >
      <div className="min-w-0 flex-1 basis-56" aria-live="polite">
        <p className="text-lg leading-snug font-semibold">{title}</p>
        {text && (
          <p
            className={`mt-0.5 text-sm ${done ? "text-emerald-950" : "text-slate-200"}`}
          >
            {text}
          </p>
        )}
      </div>
      {children}
    </div>
  );
}

function Aside({
  text,
  button,
  onClick,
}: {
  text: string;
  button: string;
  onClick: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-2 rounded-2xl border border-slate-300 bg-white px-5 py-3 text-sm text-slate-800">
      <p>{text}</p>
      <Button variant="secondary" onClick={onClick}>
        {button}
      </Button>
    </div>
  );
}

function Versions({
  versions,
  shown,
  current,
  onShow,
  onClose,
}: {
  versions: MemoirVersion[];
  shown: string;
  /** The version in use. */
  current: string | undefined;
  onShow: (id: string) => void;
  onClose: () => void;
}) {
  return (
    <section
      aria-label="Anciennes versions du mémoire"
      className="rounded-2xl border border-slate-300 bg-white px-5 py-4"
    >
      <div className="flex items-center justify-between gap-3">
        <h3 className="font-semibold text-brand-navy">Anciennes versions</h3>
        <Button variant="ghost" onClick={onClose}>
          Fermer
        </Button>
      </div>
      <ul className="mt-1 divide-y divide-slate-100 text-sm">
        {versions.map((v) => (
          <li
            key={v.id}
            className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2"
          >
            <span>
              Version {v.version}, du {formatDate(v.created_at)}
              {v.drafted === 0
                ? " : un plan"
                : v.id === current
                  ? " : en cours"
                  : ""}
            </span>
            {v.id === shown ? (
              <span className="text-slate-500">affichée</span>
            ) : (
              <Button variant="secondary" onClick={() => onShow(v.id)}>
                Voir la version {v.version}
              </Button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

// ---------- before the drafting ----------------------------------------------------------

function Plan({
  memoir,
  allRefs,
  toFill,
  menu,
  above,
  onFill,
  onChange,
}: {
  memoir: Memoir;
  allRefs: { ref: string; text: string }[];
  toFill: number;
  menu: MenuItem[];
  above: ReactNode;
  onFill: () => void;
  onChange: (m: Memoir) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [refsOpen, setRefsOpen] = useState(false);
  const generate = useAction();
  const words = memoir.sections.reduce((n, s) => n + s.word_budget, 0);
  const pages = Math.max(1, Math.ceil(words / 500));
  const size = `${plural(memoir.sections.length, "chapitre", "chapitres")}, environ ${plural(pages, "page", "pages")}${memoir.max_pages ? ` sur ${memoir.max_pages}` : ""}`;
  return (
    <div className="space-y-5">
      <Head title="Le plan de votre mémoire" text={size} menu={menu} />
      {above}
      <Band
        title="Pilao peut l'écrire maintenant"
        text="Avec l'analyse, votre profil et vos chantiers. Ce qui manque vous sera demandé, jamais inventé."
      >
        <PaidButton
          variant="bright"
          action="memoir_generation"
          label="Rédiger le mémoire"
          busy={generate.busy}
          disabled={editing}
          onClick={async () => {
            const m = await generate.run(() =>
              api<Memoir>(`/memoirs/${memoir.id}/generate`, {
                method: "POST",
              }),
            );
            if (m) onChange(m);
          }}
        />
      </Band>
      {generate.error && <Alert tone="danger">{generate.error}</Alert>}
      {toFill > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-2 rounded-2xl border border-amber-300 bg-amber-50 px-5 py-3 text-sm text-slate-900">
          <p>
            {toFill === 1
              ? "Une réponse est attendue"
              : `${toFill} réponses sont attendues`}
            . Vous pouvez les donner avant, ou dans le texte après.
          </p>
          <Button variant="secondary" onClick={onFill}>
            Répondre avant de rédiger
          </Button>
        </div>
      )}
      <section className="rounded-2xl border border-slate-300 bg-white px-5 py-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="min-w-0 flex-1 basis-56 text-sm text-slate-600">
            {OUTLINE_SOURCE[memoir.outline_source]}.
          </p>
          {!editing && (
            <Button variant="secondary" onClick={() => setEditing(true)}>
              Changer le plan
            </Button>
          )}
        </div>
        {editing ? (
          <div className="mt-4">
            <OutlineEditor
              memoir={memoir}
              allRefs={allRefs}
              onSaved={(m) => {
                setEditing(false);
                onChange(m);
              }}
              onCancel={() => setEditing(false)}
            />
          </div>
        ) : (
          <PlanList memoir={memoir} />
        )}
      </section>
      <CalmRow
        id="bloc-references"
        title="Vos chantiers cités en exemple"
        summary={referencesLine(memoir)}
        open={refsOpen}
        onToggle={() => setRefsOpen(!refsOpen)}
      >
        <ReferencesList memoir={memoir} editable onChange={onChange} />
      </CalmRow>
    </div>
  );
}

function PlanList({ memoir }: { memoir: Memoir }) {
  return (
    <ol className="mt-2 divide-y divide-slate-100">
      {memoir.sections.map((s, i) => {
        const { mark, name } = numbered(s.title, i);
        return (
          <li key={s.id} className="flex items-baseline gap-3 py-2.5">
            <span className="w-6 shrink-0 text-right text-sm font-semibold text-slate-500 tabular-nums">
              {mark}
            </span>
            <span className="min-w-0 flex-1 font-medium text-brand-navy">
              {name}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

// ---------- the memoir written -----------------------------------------------------------

function Written({
  bidId,
  memoir,
  allRefs,
  active,
  readOnly,
  menu,
  above,
  onChange,
  onRefresh,
  onExport,
  notify,
}: {
  bidId: string;
  memoir: Memoir;
  allRefs: { ref: string; text: string }[];
  active: boolean;
  readOnly: boolean;
  menu: (more: MenuItem[]) => MenuItem[];
  above: ReactNode;
  onChange: (m: Memoir) => void;
  onRefresh: () => void;
  onExport: () => void;
  notify: Notify;
}) {
  const { me } = useMe();
  const beside = assisted(me);
  const { sections } = memoir;
  const generating = memoir.status === "generating";
  // the open chapter is in the address: the assistant, a link and « Retour » all speak it
  const asked = useSearchParams().get("chapitre");
  const open = sections.find((s) => s.id === asked) ?? null;
  const [block, setBlock] = useState<"review" | "noticed" | "matrix" | null>(
    null,
  );
  const toggle = (id: "review" | "noticed" | "matrix") => () => {
    if (block !== id && open) goTo(null);
    setBlock(block === id ? null : id);
  };
  const [plan, setPlan] = useState(false);
  const table = useApi<ToFillTable>(
    generating || readOnly ? null : `/bids/${bidId}/to-fill`,
  );
  const box = useRef<HTMLDivElement>(null);

  // --- one chapter at a time, brought into view
  const [target, setTarget] = useState({ n: 0, point: false });
  const openId = active ? (open?.id ?? null) : null;
  useEffect(() => {
    const row = openId && document.getElementById(`chapter-${openId}`);
    if (!row) return;
    const point = target.point
      ? row.querySelector("[data-point], [data-change]") // a change is settled first
      : null;
    if (point) point.scrollIntoView({ block: "center" });
    else row.scrollIntoView({ block: "start" });
  }, [openId, target]);
  function goTo(id: string | null, point = false) {
    if (id) setBlock(null);
    setTarget((t) => ({ n: t.n + 1, point })); // again, when it is open already
    window.history.replaceState(
      null,
      "",
      `/dossiers/${bidId}?onglet=memoire${id ? `&chapitre=${id}` : ""}`,
    );
  }

  // --- what the assistant beside sees
  const title = open?.title;
  useEffect(() => {
    if (!active) return;
    if (generating || readOnly) return leaveDesk();
    putDesk({
      bid: bidId,
      step: "memoire",
      chapter: openId && title ? { id: openId, title } : null,
    });
  }, [active, generating, readOnly, bidId, openId, title]);

  const states = sections.map(stateOf);
  const left = pointsLeft(sections);
  const failed = states.filter((s) => s === "failed").length;
  const unread = states.filter((s) => s !== "read").length;
  const written = states.filter((s) => s !== "writing").length;
  const pointed = pointedChapter(sections);

  function read(m: Memoir) {
    onChange(m);
    const next = open && nextToRead(m.sections, open.id);
    if (next) return goTo(next.id);
    goTo(null);
    box.current?.scrollIntoView({ block: "start" });
    if (!pointsLeft(m.sections)) notify({ text: "Tout est relu." });
  }

  const band = readOnly ? null : generating ? (
    <Band
      title={`Pilao rédige votre mémoire : ${plural(written, "chapitre", "chapitres")} sur ${sections.length}`}
      text="Vous pouvez quitter la page : le travail continue."
    >
      <div
        aria-hidden
        className="h-1.5 w-full overflow-hidden rounded-full bg-white/20"
      >
        <div
          className="h-full rounded-full bg-brand-green motion-safe:transition-[width]"
          style={{
            width: `${(100 * written) / Math.max(sections.length, 1)}%`,
          }}
        />
      </div>
    </Band>
  ) : pointed ? (
    <Band
      title={
        left
          ? `${plural(left, "point", "points")} à voir avec vous`
          : `${plural(failed, "chapitre", "chapitres")} à refaire`
      }
      text={
        left
          ? "Le reste est écrit. Vous pouvez tout relire, ou seulement ces points."
          : "La rédaction n'a pas abouti. Le reste est écrit."
      }
    >
      <Button variant="bright" onClick={() => goTo(pointed.id, true)}>
        {left > 1 ? "Voir le premier" : left ? "Voir ce point" : "Le voir"}
      </Button>
    </Band>
  ) : (
    <Band
      done
      title="Votre mémoire est prêt"
      text={
        unread
          ? `Il vous reste ${plural(unread, "chapitre", "chapitres")} à relire.`
          : "Vous avez tout relu."
      }
    >
      <Button onClick={onExport}>Télécharger</Button>
    </Band>
  );
  return (
    <SourceViewer>
      <div ref={box} className="scroll-mt-20 space-y-5">
        <Head
          title="Mémoire technique"
          text={generating ? undefined : memoirLine(memoir)}
          menu={
            generating
              ? []
              : menu([
                  {
                    label: "Exigences du CCTP",
                    icon: "check",
                    onSelect: () => {
                      goTo(null);
                      setBlock("matrix");
                      requestAnimationFrame(() =>
                        document
                          .getElementById("bloc-conformite")
                          ?.scrollIntoView({ block: "start" }),
                      );
                    },
                  },
                  {
                    label: "Voir le plan et vos chantiers",
                    icon: "documents",
                    onSelect: () => setPlan(true),
                  },
                ])
          }
        />
        {above}
        {plan && (
          <section
            aria-label="Le plan du mémoire"
            className="rounded-2xl border border-slate-300 bg-white px-5 py-4"
          >
            <div className="flex items-start justify-between gap-3">
              <p className="pt-2 text-sm text-slate-600">
                {OUTLINE_SOURCE[memoir.outline_source]}.
              </p>
              <Button variant="ghost" onClick={() => setPlan(false)}>
                Fermer
              </Button>
            </div>
            <PlanList memoir={memoir} />
            <h3 className="mt-4 font-semibold text-brand-navy">
              Vos chantiers cités en exemple
            </h3>
            <ReferencesList
              memoir={memoir}
              editable={false}
              onChange={onChange}
            />
          </section>
        )}
        {band}
        {!generating && memoir.page_warning && (
          <Alert tone="warning">{memoir.page_warning}</Alert>
        )}
        <div className="space-y-2">
          {sections.map((s, i) => (
            <ChapterRow
              key={s.id}
              bidId={bidId}
              section={s}
              index={i}
              sections={sections}
              table={table.data}
              textOf={Object.fromEntries(allRefs.map((r) => [r.ref, r.text]))}
              assisted={beside}
              readOnly={readOnly}
              open={open?.id === s.id}
              last={nextToRead(sections, s.id) === null}
              onToggle={() => goTo(open?.id === s.id ? null : s.id)}
              onRead={read}
              onChange={onChange}
              notify={notify}
            />
          ))}
        </div>
        {!generating && (
          <div className="space-y-2">
            <ReviewRow
              memoir={memoir}
              readOnly={readOnly}
              open={block === "review"}
              onToggle={toggle("review")}
              onChange={onChange}
              onRefresh={onRefresh}
              onChapter={(id) => goTo(id)}
            />
            <NoticedRow
              memoir={memoir}
              open={block === "noticed"}
              onToggle={toggle("noticed")}
            />
            <ConformityRowCard
              memoir={memoir}
              readOnly={readOnly}
              open={block === "matrix"}
              onToggle={toggle("matrix")}
              onChange={onChange}
              onRefresh={onRefresh}
              onChapter={(id) => goTo(id)}
            />
          </div>
        )}
        {!generating && (
          <p className="text-sm text-slate-500">
            C&apos;est un brouillon : relisez-le avant de l&apos;envoyer.
          </p>
        )}
      </div>
    </SourceViewer>
  );
}
