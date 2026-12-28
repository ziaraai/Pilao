/**
 * The page « Dossiers » (ADR-102): its tabs, its order, the days left and where each dossier
 * stands. The whole list is here: the tabs and the search answer at once.
 */
import { daysLeft } from "@/lib/dossier";
import type { Tone } from "@/lib/labels";
import { matchesWords } from "@/lib/list-filters";
import type { BidItem, BidKind, BidProgress, BidStage } from "@/lib/types";

export type BidTab = "en-cours" | "deposes" | "termines" | "archives";

export const BID_TABS: readonly { id: BidTab; label: string }[] = [
  { id: "en-cours", label: "En cours" },
  { id: "deposes", label: "Déposés" },
  { id: "termines", label: "Terminés" },
  { id: "archives", label: "Archivés" },
];

const OPEN = ["to_review", "in_progress"];

type Dated = Pick<BidItem, "status" | "deadline_at"> & {
  archived_at?: string | null;
};

export function tabOf(bid: Pick<BidItem, "status" | "archived_at">): BidTab {
  if (bid.archived_at) return "archives";
  if (OPEN.includes(bid.status)) return "en-cours";
  return bid.status === "submitted" ? "deposes" : "termines";
}

/** By its title, its buyer, its reference or its lot. */
export function matchesBid(q: string, bid: BidItem): boolean {
  return matchesWords(q, [
    bid.title,
    bid.buyer_name,
    bid.reference,
    bid.lot_label,
  ]);
}

export function countTabs(
  bids: readonly BidItem[],
  q: string,
): Record<BidTab, number> {
  const counts = { "en-cours": 0, deposes: 0, termines: 0, archives: 0 };
  for (const bid of bids) if (matchesBid(q, bid)) counts[tabOf(bid)] += 1;
  return counts;
}

function isPassed(bid: Dated, now: Date): boolean {
  return bid.deadline_at !== null && new Date(bid.deadline_at) <= now;
}

const by = (
  date: (bid: BidItem) => string | null | undefined,
  sign: 1 | -1,
) => {
  const time = (bid: BidItem) => {
    const iso = date(bid);
    return iso ? sign * Date.parse(iso) : Infinity; // without a date: last
  };
  return (a: BidItem, b: BidItem) => {
    const [x, y] = [time(a), time(b)];
    return x === y ? 0 : x - y;
  };
};

/** The dossiers of a tab. In progress: the nearest date first, and apart, those whose date is
 * passed. Elsewhere: the latest first. */
export function inTab(
  bids: readonly BidItem[],
  tab: BidTab,
  q: string,
  now: Date,
): { rows: BidItem[]; passed: BidItem[] } {
  const found = bids.filter((b) => tabOf(b) === tab && matchesBid(q, b));
  const latest = by((b) => b.deadline_at, -1);
  if (tab === "archives")
    return { rows: found.sort(by((b) => b.archived_at, -1)), passed: [] };
  if (tab !== "en-cours") return { rows: found.sort(latest), passed: [] };
  return {
    rows: found
      .filter((b) => !isPassed(b, now))
      .sort(by((b) => b.deadline_at, 1)),
    passed: found.filter((b) => isPassed(b, now)).sort(latest),
  };
}

/** « 8 jours », « Demain », « Date passée »: only while the answer is still to be sent. */
export function countdown(
  bid: Dated,
  now: Date,
): { text: string; tone: Tone } | null {
  if (!bid.deadline_at || bid.archived_at || !OPEN.includes(bid.status))
    return null;
  if (isPassed(bid, now)) return { text: "Date passée", tone: "danger" };
  const days = daysLeft(bid.deadline_at, now);
  const text =
    days === 0 ? "Aujourd'hui" : days === 1 ? "Demain" : `${days} jours`;
  return {
    text,
    tone: days <= 3 ? "danger" : days <= 10 ? "warning" : "neutral",
  };
}

const STAGES: { key: BidStage; label: string }[] = [
  { key: "dce", label: "DCE" },
  { key: "analysis", label: "Analyse" },
  { key: "memoir", label: "Mémoire" },
  { key: "submitted", label: "Déposé" },
];
// a consultation (ADR-052): documents received, prices, quote, sent
const CONSULTATION_STAGES: { key: BidStage; label: string }[] = [
  { key: "dce", label: "Documents" },
  { key: "prices", label: "Prix" },
  { key: "quote", label: "Devis" },
  { key: "submitted", label: "Envoyé" },
];

export function stagesOf(kind: BidKind | undefined) {
  return kind === "consultation" ? CONSULTATION_STAGES : STAGES;
}

/** How many steps are done, and what comes next in a few words. */
export function progressOf(
  bid: Pick<BidProgress, "kind" | "done" | "next_step" | "waiting">,
): { done: number; total: number; text: string | null } {
  const stages = stagesOf(bid.kind);
  const next = bid.next_step;
  return {
    done: stages.filter((s) => bid.done.includes(s.key)).length,
    total: stages.length,
    text: next
      ? `${bid.waiting ? "Pilao y travaille" : "À faire"} : ${next.charAt(0).toLowerCase()}${next.slice(1)}`
      : null,
  };
}
