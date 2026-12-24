/**
 * Puts the PDF reader (Mozilla's PDF.js) in public/pdfjs/, before each build and each start in
 * development. It is served as it is, and asked for only when a PDF opens: no page carries it.
 * The « legacy » files run on the phones of the last few years too.
 */
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const web = join(dirname(fileURLToPath(import.meta.url)), "..");
const from = join(web, "node_modules/pdfjs-dist");
const { version } = JSON.parse(
  readFileSync(join(from, "package.json"), "utf8"),
);
const to = join(web, "public/pdfjs");
const here = join(to, version);

const FILES = {
  "legacy/build/pdf.min.mjs": "pdf.mjs",
  "legacy/build/pdf.worker.min.mjs": "worker.mjs",
  "legacy/web/pdf_viewer.mjs": "viewer.mjs",
  "legacy/web/pdf_viewer.css": "viewer.css",
  LICENSE: "LICENSE",
  cmaps: "cmaps", // the letters of some old PDF
  standard_fonts: "fonts", // Arial, Times… when the file does not carry them
  wasm: "wasm", // the pictures of the scanners (JPEG 2000, JBIG2)
  iccs: "iccs",
  "web/images": "images", // the small signs of the notes, the page being drawn
};

if (!existsSync(join(here, "LICENSE"))) {
  rmSync(to, { recursive: true, force: true }); // the version before
  mkdirSync(here, { recursive: true });
  const last = "LICENSE"; // written at the end: a copy cut short is done again
  for (const name of [...Object.keys(FILES).filter((n) => n !== last), last])
    cpSync(join(from, name), join(here, FILES[name]), { recursive: true });
}
