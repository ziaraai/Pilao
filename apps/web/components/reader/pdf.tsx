"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import {
  Bar,
  BarButton,
  BarLine,
  FullButton,
  PageTurner,
  ReaderFrame,
  SearchBar,
  Zoom,
} from "@/components/reader/bar";
import { Thumbs } from "@/components/reader/thumbs";
import { usePinch } from "@/components/reader/use-pinch";
import { Spinner } from "@/components/ui";
import {
  countLabel,
  nextZoom,
  openPdf,
  PDFJS,
  type PdfFile,
  pdfTools,
} from "@/lib/pdf";

type PdfViewer = InstanceType<
  typeof import("pdfjs-dist/web/pdf_viewer.mjs").PDFViewer
>;
type EventBus = InstanceType<
  typeof import("pdfjs-dist/web/pdf_viewer.mjs").EventBus
>;

const FITS = [
  { value: "auto", label: "Ajusté" },
  { value: "page-width", label: "Largeur" },
  { value: "page-fit", label: "Page entière" },
];
const NARROW = 560; // px: a phone
const WIDE = 768; // px (@3xl): there is room for the small pages beside the big one

/** Brings a found word in sight: the pages move, never the screen around them. */
function bring(container: HTMLElement, found: Element) {
  const [area, word] = [
    container.getBoundingClientRect(),
    found.getBoundingClientRect(),
  ];
  container.scrollTop += word.top - area.top - area.height / 3;
  if (word.left < area.left || word.right > area.right)
    container.scrollLeft += word.left - area.left - area.width / 3;
}

/** A PDF of Pilao, read as in a real reader (ADR-082). */
export default function PdfReader({
  fileId,
  name,
  wanted,
  primary = false,
  preparing = "Ouverture du fichier…",
  onFail,
}: {
  fileId: string;
  name: string;
  /** The page to show first. */
  wanted: number | null;
  primary?: boolean;
  preparing?: string;
  /** The browser cannot read it: the caller shows it another way. */
  onFail: (error: unknown) => void;
}) {
  const row = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const viewer = useRef<PdfViewer | null>(null);
  const bus = useRef<EventBus | null>(null);
  const failed = useRef(onFail);
  const first = useRef(wanted);
  const [file, setFile] = useState<PdfFile | null>(null);
  const [ready, setReady] = useState(false);
  const [page, setPage] = useState(1);
  const [scale, setScale] = useState(1);
  const [fit, setFit] = useState<string | null>("auto");
  const [wide, setWide] = useState(false);
  const [asks, setAsks] = useState<boolean | null>(null); // the small pages; null: if there is room
  const [full, setFull] = useState(false);
  const [words, setWords] = useState("");
  const [search, setSearch] = useState(false);
  const [asked, setAsked] = useState(0);
  const [matches, setMatches] = useState({ current: 0, total: 0 });
  const [searching, setSearching] = useState(false);

  useEffect(() => {
    failed.current = onFail;
    first.current = wanted;
  });

  useEffect(() => {
    const container = box.current;
    if (!container) return;
    let stopped = false;
    let close = () => {};
    async function start(into: HTMLDivElement) {
      const tools = await pdfTools();
      if (stopped) return;
      const task = openPdf(tools, fileId);
      close = () => void task.destroy();
      const pdf = await task.promise;
      if (stopped) return;
      const { EventBus, LinkTarget, PDFFindController, PDFLinkService } =
        tools.viewer;
      const eventBus = new EventBus();
      const linkService = new PDFLinkService({
        eventBus,
        externalLinkTarget: LinkTarget.BLANK,
        externalLinkRel: "noopener noreferrer nofollow",
      });
      const findController = new PDFFindController({ eventBus, linkService });
      const reach = findController.scrollMatchIntoView.bind(findController);
      findController.scrollMatchIntoView = (match) =>
        reach({
          ...match,
          element:
            match.element &&
            ({
              scrollIntoView: () => bring(into, match.element),
            } as HTMLElement),
        });
      const shown = new tools.viewer.PDFViewer({
        container: into,
        eventBus,
        linkService,
        findController,
        removePageBorders: into.clientWidth < NARROW, // the whole width for the page
        imageResourcesPath: `${PDFJS}/images/`,
        annotationMode: 1, // the fields as they are filled in, the links that open
        // a phone has little memory: the part looked at is drawn again when it grows
        maxCanvasPixels: window.matchMedia("(pointer: coarse)").matches
          ? 5_242_880
          : 2 ** 25,
      });
      linkService.setViewer(shown);
      eventBus.on("pagesinit", () => {
        shown.currentScaleValue = "auto";
        const page = first.current;
        if (page && page > 1)
          shown.currentPageNumber = Math.min(page, pdf.numPages);
        setReady(true);
      });
      eventBus.on("pagechanging", (e: { pageNumber: number }) =>
        setPage(e.pageNumber),
      );
      eventBus.on(
        "scalechanging",
        (e: { scale: number; presetValue?: string }) => {
          setScale(e.scale);
          setFit(e.presetValue ?? null);
        },
      );
      const count = (e: { matchesCount: { current: number; total: number } }) =>
        setMatches(e.matchesCount);
      eventBus.on("updatefindmatchescount", count);
      eventBus.on(
        "updatefindcontrolstate",
        (e: {
          state: number;
          matchesCount: { current: number; total: number };
        }) => {
          count(e);
          setSearching(e.state === tools.viewer.FindState.PENDING);
        },
      );
      shown.setDocument(pdf);
      linkService.setDocument(pdf);
      viewer.current = shown;
      bus.current = eventBus;
      setPage(1);
      setFile(pdf);
      const follow = new ResizeObserver(() => {
        const how = shown.currentScaleValue;
        if (FITS.some((f) => f.value === how)) shown.currentScaleValue = how;
        shown.update();
      });
      follow.observe(into);
      close = () => {
        follow.disconnect();
        linkService.setDocument(null);
        shown.setDocument(null);
        viewer.current = null;
        bus.current = null;
        void task.destroy();
      };
    }
    start(container).catch((err: unknown) => {
      if (!stopped) failed.current(err);
    });
    return () => {
      stopped = true;
      setFile(null);
      setReady(false);
      close();
    };
  }, [fileId]);

  // The assistant opens beside the page, or the whole screen is asked for: the small pages follow.
  useEffect(() => {
    const el = row.current;
    if (!el) return;
    let before: boolean | null = null;
    const follow = new ResizeObserver(() => {
      const now = el.clientWidth >= WIDE;
      if (el.clientWidth === 0 || now === before) return;
      before = now;
      setWide(now);
      setAsks(null);
    });
    follow.observe(el);
    return () => follow.disconnect();
  }, []);

  // The same file opened at another page (a source of the analysis, the assistant).
  useEffect(() => {
    if (ready && wanted && viewer.current)
      viewer.current.currentPageNumber = Math.min(
        wanted,
        viewer.current.pagesCount,
      );
  }, [ready, wanted]);

  usePinch(box, (scaleFactor, { x, y }) =>
    viewer.current?.updateScale({
      drawingDelay: 300,
      scaleFactor,
      origin: [x, y],
    }),
  );

  const panel = asks ?? (primary && wide && (file?.numPages ?? 0) > 1);

  const go = (n: number) => {
    if (viewer.current) viewer.current.currentPageNumber = n;
  };
  /** Around what is in the middle of the screen: that part stays there. */
  const zoomTo = (size: number) => {
    const area = box.current?.getBoundingClientRect();
    if (viewer.current && area)
      viewer.current.updateScale({
        scaleFactor: size / viewer.current.currentScale,
        origin: [area.left + area.width / 2, area.top + area.height / 2],
      });
  };
  const find = useCallback(
    (query: string, type: "" | "again", findPrevious = false) => {
      setSearching(query.trim() !== "");
      bus.current?.dispatch("find", {
        source: null,
        type,
        query: query.trim(),
        caseSensitive: false,
        entireWord: false,
        highlightAll: true,
        findPrevious,
        matchDiacritics: false,
      });
    },
    [],
  );
  const openSearch = useCallback(() => {
    setSearch(true);
    setAsked((n) => n + 1);
  }, []);
  const closeSearch = () => {
    setSearch(false);
    setWords("");
    bus.current?.dispatch("findbarclose", { source: null });
    box.current?.focus();
  };

  return (
    <ReaderFrame
      label={name}
      full={full}
      onFull={setFull}
      onSearch={openSearch}
      primary={primary}
    >
      <Bar>
        <div className="flex items-center gap-1">
          <BarButton
            icon="panel"
            label="Toutes les pages"
            pressed={panel}
            disabled={!ready}
            onClick={() => setAsks(!panel)}
          />
          <PageTurner page={page} pages={file?.numPages ?? 1} onGo={go} />
        </div>
        <Zoom
          scale={scale}
          fit={fit}
          fits={FITS}
          onScale={zoomTo}
          onFit={(f) => {
            if (viewer.current) viewer.current.currentScaleValue = f;
          }}
          onStep={(d) => zoomTo(nextZoom(scale, d))}
        />
        <div className="flex items-center">
          <BarButton
            icon="rotate"
            label="Tourner"
            disabled={!ready}
            onClick={() => {
              const shown = viewer.current;
              if (!shown) return;
              const here = shown.currentPageNumber;
              shown.pagesRotation = (shown.pagesRotation + 90) % 360;
              shown.currentPageNumber = here; // the pages above changed height
            }}
          />
          <BarButton
            icon="tenders"
            label="Chercher"
            pressed={search}
            disabled={!ready}
            onClick={() => (search ? closeSearch() : openSearch())}
          />
          <BarLine />
          <FullButton full={full} onFull={setFull} />
        </div>
      </Bar>
      {search && (
        <SearchBar
          words={words}
          asked={asked}
          onWords={(w) => {
            setWords(w);
            setMatches({ current: 0, total: 0 });
            find(w, "");
          }}
          onNext={() => find(words, "again")}
          onPrevious={() => find(words, "again", true)}
          onClose={closeSearch}
          found={countLabel(matches, searching)}
          none={!searching && matches.total === 0}
        />
      )}
      <div ref={row} className="relative flex min-h-0 flex-1">
        {panel && file && (
          <Thumbs
            file={file}
            page={page}
            onGo={(n) => {
              go(n);
              if (!wide) setAsks(false); // they cover the page
            }}
          />
        )}
        <div className="relative min-w-0 flex-1">
          <div
            ref={box}
            tabIndex={0}
            aria-label="Pages du fichier"
            className="absolute inset-0 touch-pan-x touch-pan-y overflow-auto focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-navy"
          >
            <div className="pdfViewer" />
          </div>
          {!ready && (
            <p
              role="status"
              className="absolute inset-0 flex items-center justify-center gap-2 text-sm text-slate-600"
            >
              <Spinner /> {preparing}
            </p>
          )}
        </div>
      </div>
    </ReaderFrame>
  );
}
