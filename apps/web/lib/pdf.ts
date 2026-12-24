/** The PDF reader of Mozilla (PDF.js), asked for when a PDF opens: `scripts/pdfjs.mjs` puts its
 * files in `public/pdfjs/`, no page of the application carries it. */

import { API_URL } from "./api";

type Core = typeof import("pdfjs-dist");
type Viewer = typeof import("pdfjs-dist/web/pdf_viewer.mjs");
export type PdfFile = import("pdfjs-dist").PDFDocumentProxy;
export type PdfTools = { core: Core; viewer: Viewer };

export const PDFJS = "/pdfjs/6.5.438"; // the version of package.json
const PIECE = 512 * 1024; // a heavy plan is read by pieces: only those of the pages shown

let tools: Promise<PdfTools> | null = null;

function style(href: string): Promise<void> {
  return new Promise((done, failed) => {
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = href;
    link.onload = () => done();
    link.onerror = () => failed(new Error("stylesheet"));
    document.head.append(link);
  });
}

async function load(): Promise<PdfTools> {
  const [core] = await Promise.all([
    import(/* turbopackIgnore: true */ `${PDFJS}/pdf.mjs`) as Promise<Core>,
    style(`${PDFJS}/viewer.css`),
  ]);
  core.GlobalWorkerOptions.workerSrc = `${PDFJS}/worker.mjs`;
  const viewer = (await import(
    /* turbopackIgnore: true */ `${PDFJS}/viewer.mjs`
  )) as Viewer;
  return { core, viewer };
}

export function pdfTools(): Promise<PdfTools> {
  tools ??= load().catch((err: unknown) => {
    tools = null; // the network was cut: the next file tries again
    throw err;
  });
  return tools;
}

/** Opens a file of Pilao; its rights are checked at each piece asked for. */
export function openPdf({ core }: PdfTools, fileId: string) {
  const at = (folder: string) =>
    new URL(`${PDFJS}/${folder}/`, window.location.origin).href;
  return core.getDocument({
    url: `${API_URL}/files/${fileId}/content`,
    withCredentials: true,
    rangeChunkSize: PIECE,
    disableStream: true,
    disableAutoFetch: true,
    cMapUrl: at("cmaps"),
    standardFontDataUrl: at("fonts"),
    wasmUrl: at("wasm"),
    iccUrl: at("iccs"),
  });
}

/** The page typed in the bar, inside the file; null when it is not a number. */
export function goTo(typed: string, pages: number): number | null {
  const n = Number.parseInt(typed.trim(), 10);
  return Number.isNaN(n) ? null : Math.min(Math.max(n, 1), Math.max(pages, 1));
}

export function countLabel(
  { current, total }: { current: number; total: number },
  searching: boolean,
): string {
  if (current > 0) return `${current} sur ${total}`;
  if (total > 0) return `${total} trouvé${total > 1 ? "s" : ""}`;
  return searching ? "Recherche…" : "Aucun résultat";
}

const SIZES = [0.25, 0.33, 0.5, 0.67, 0.8, 1, 1.25, 1.5, 2, 2.5, 3, 4, 5];

/** The size after this one, or before it; the same at the end. */
export function nextZoom(scale: number, direction: 1 | -1): number {
  const next =
    direction > 0
      ? SIZES.find((s) => s > scale + 0.01)
      : SIZES.findLast((s) => s < scale - 0.01);
  return next ?? (direction > 0 ? scale : Math.min(scale, SIZES[0]!));
}

export function zoomLabel(scale: number): string {
  return `${Math.round(scale * 100)}\u00a0%`;
}
