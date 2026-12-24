/**
 * The files joined to a question of the assistant (ADR-085), before they leave: nothing is sent
 * until « Envoyer ». A quote, a paper of the company, the pieces of a DCE: Pilao looks at them.
 */
import type { AssistantCard } from "@/lib/assistant";
import { isPhoto } from "@/lib/photos";
import { IMPORT_ACCEPT, quotesIn } from "@/lib/quote-import";
import { acceptsFile, mergeFiles } from "@/lib/upload";

/** One paper: a file, or the photos of its pages. `card`: sent already, never twice. */
export type Joined = { files: File[]; card: AssistantCard | null };

export const MOST = 10; // in one question, like the server
/** Beyond, a DCE goes by its dossier: it is sent there in parts, up to 1 Go (ADR-065). */
export const HEAVIEST = 50 * 1024 * 1024;
export const JOIN_ACCEPT = `${IMPORT_ACCEPT},.zip`;

const waits = (one: Joined) => one.card === null;
const inPhotos = (one: Joined) => isPhoto(one.files[0]);

/** What is chosen, dropped or pasted, added to what is there; `refused`: why some is not. */
export function join(
  joined: Joined[],
  added: File[],
): { joined: Joined[]; refused: string | null } {
  const heavy = added.filter((f) => f.size > HEAVIEST);
  const known = added.filter(
    (f) => !heavy.includes(f) && acceptsFile(f.name, f.type, JOIN_ACCEPT),
  );
  const odd = added.filter((f) => !known.includes(f) && !heavy.includes(f));
  let next = joined;
  for (const files of quotesIn(known)) {
    const photos = isPhoto(files[0]);
    // photos taken one by one are the pages of the same paper
    const same = photos ? next.find((j) => waits(j) && inPhotos(j)) : undefined;
    if (same)
      next = next.map((j) =>
        j === same ? { ...j, files: mergeFiles(j.files, files) } : j,
      );
    else if (!twice(next, files)) next = [...next, { files, card: null }];
  }
  const refused = odd.length
    ? `« ${odd[0].name} » ne se lit pas : joignez un PDF, un Word, un Excel, un ZIP ou une photo.`
    : heavy.length
      ? `« ${heavy[0].name} » est trop lourd pour la conversation : déposez-le dans l'étape DCE du dossier.`
      : next.length > MOST
        ? `${MOST} fichiers au plus à la fois.`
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

/** What is said when files come without a word. */
export function questionWith(text: string, files: number): string {
  if (text.trim() || files === 0) return text.trim();
  return files > 1 ? `Voici ${files} fichiers.` : "Voici un fichier.";
}

/** What the server says of a file sent. */
export type GivenFile = {
  id: string;
  filename: string;
  seen: string;
  href: string;
};

export function fileCard(item: GivenFile): AssistantCard {
  const seen = item.seen.charAt(0).toUpperCase() + item.seen.slice(1);
  return {
    kind: "file",
    id: item.id,
    title: item.filename,
    detail: seen || "Fichier joint",
    href: item.href,
    draft: false,
  };
}
