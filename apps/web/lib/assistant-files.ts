/**
 * The quotes joined to a question of the assistant (ADR-081), before they leave: nothing is
 * sent nor paid until « Envoyer ».
 */
import type { AssistantCard } from "@/lib/assistant";
import { isPhoto } from "@/lib/photos";
import { IMPORT_ACCEPT, quotesIn } from "@/lib/quote-import";
import { acceptsFile, mergeFiles } from "@/lib/upload";

/** One quote: a file, or the photos of its pages. `card`: deposited already, never twice. */
export type Joined = { files: File[]; card: AssistantCard | null };

export const MOST = 5; // quotes in one question

const waits = (one: Joined) => one.card === null;
const inPhotos = (one: Joined) => isPhoto(one.files[0]);

/** What is chosen, dropped or pasted, added to what is there; `refused`: why some is not. */
export function join(
  joined: Joined[],
  added: File[],
): { joined: Joined[]; refused: string | null } {
  const known = added.filter((f) => acceptsFile(f.name, f.type, IMPORT_ACCEPT));
  const odd = added.filter((f) => !known.includes(f));
  let next = joined;
  for (const files of quotesIn(known)) {
    const photos = isPhoto(files[0]);
    // photos taken one by one are the pages of the same quote
    const same = photos ? next.find((j) => waits(j) && inPhotos(j)) : undefined;
    if (same)
      next = next.map((j) =>
        j === same ? { ...j, files: mergeFiles(j.files, files) } : j,
      );
    else if (!twice(next, files)) next = [...next, { files, card: null }];
  }
  const refused = odd.length
    ? `« ${odd[0].name} » ne se lit pas : joignez un Excel, un PDF, un Word ou une photo.`
    : next.length > MOST
      ? `${MOST} devis au plus à la fois.`
      : null;
  return { joined: next.slice(0, MOST), refused };
}

const twice = (joined: Joined[], files: File[]) =>
  joined.some((j) => waits(j) && mergeFiles(j.files, files).length === 1);

/** « Devis Dupont.xlsx », « 3 photos ». */
export function joinedName(one: Joined): string {
  return one.files.length > 1
    ? `${one.files.length} photos`
    : one.files[0].name;
}

/** Those still to deposit: what they will cost. */
export function toDeposit(joined: Joined[]): number {
  return joined.filter(waits).length;
}

/** The question, or what a file alone asks. */
export function questionWith(text: string, files: number): string {
  if (text.trim() || files === 0) return text.trim();
  return files > 1 ? "Lis ces devis." : "Lis ce devis.";
}

export function fileCard(item: {
  id: string;
  filename: string;
}): AssistantCard {
  return {
    kind: "import",
    id: item.id,
    title: item.filename,
    detail: "Devis joint",
    href: `/crm/devis/importer/${item.id}`,
    draft: false,
  };
}
