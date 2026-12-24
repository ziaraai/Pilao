"use client";

import { useEffect, useRef, useState } from "react";

import { Icon, type IconName } from "@/components/icon";
import { Spinner } from "@/components/ui";
import { type Joined, joinedName } from "@/lib/assistant-files";
import { isPhoto, numbered } from "@/lib/photos";

type Way = "files" | "photos" | "camera";

/** What « + » adds. A new way to add something is a line here. */
const WAYS: {
  way: Way;
  icon: IconName;
  label: string;
  hint: string;
  colour: string;
  /** Only where a finger holds the camera. */
  touch?: boolean;
}[] = [
  {
    way: "files",
    icon: "documents",
    label: "Ajouter un fichier",
    hint: "Devis, attestation, pièce d'un DCE…",
    colour: "bg-sky-100 text-sky-800",
  },
  {
    way: "photos",
    icon: "photo",
    label: "Ajouter une photo",
    hint: "Une image déjà enregistrée",
    colour: "bg-violet-100 text-violet-800",
  },
  {
    way: "camera",
    icon: "camera",
    label: "Prendre une photo",
    hint: "Un papier, page par page",
    colour: "bg-emerald-100 text-emerald-800",
    touch: true,
  },
];

/** « + »: a menu, everywhere the same (ADR-082). */
export function JoinButton({
  onFiles,
  disabled,
}: {
  onFiles: (files: File[]) => void;
  disabled: boolean;
}) {
  const inputs = useRef<Partial<Record<Way, HTMLInputElement | null>>>({});
  const box = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const shots = useRef(0);
  const [ways, setWays] = useState<typeof WAYS | null>(null); // null: closed
  const open = ways !== null;

  useEffect(() => {
    if (!open) return;
    list.current?.querySelector("button")?.focus({ preventScroll: true });
    const away = (e: Event) => {
      if (!box.current?.contains(e.target as Node)) setWays(null);
    };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);

  function picked(e: React.ChangeEvent<HTMLInputElement>, taken = false) {
    const found = Array.from(e.target.files ?? []);
    e.target.value = ""; // the same file can be picked again
    onFiles(taken ? numbered(found, shots.current) : found);
    if (taken) shots.current += found.length;
  }

  function close() {
    setWays(null);
    box.current?.querySelector("button")?.focus();
  }

  function keys(e: React.KeyboardEvent) {
    if (!open) return;
    const all = Array.from(list.current?.querySelectorAll("button") ?? []);
    const at = all.indexOf(document.activeElement as HTMLButtonElement);
    const to = {
      ArrowDown: at + 1,
      ArrowUp: at < 0 ? -1 : at - 1,
      Home: 0,
      End: -1,
    }[e.key];
    if (e.key === "Escape") {
      e.stopPropagation(); // the menu closes, not the assistant
      close();
    } else if (e.key === "Tab") setWays(null);
    else if (to !== undefined) {
      e.preventDefault();
      all.at(to % all.length)?.focus();
    }
  }

  return (
    <div ref={box} className="relative" onKeyDown={keys}>
      <button
        type="button"
        aria-label="Ajouter un fichier ou une photo"
        title="Ajouter un fichier ou une photo"
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => {
          const touch = window.matchMedia("(pointer: coarse)").matches;
          setWays(open ? null : WAYS.filter((w) => touch || !w.touch));
        }}
        className={`grid h-11 w-11 shrink-0 place-items-center rounded-full text-slate-900 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-brand-navy disabled:opacity-40 ${open ? "bg-slate-100" : ""}`}
      >
        <Icon
          name="plus"
          className={`h-5 w-5 transition-transform duration-200 motion-reduce:transition-none ${open ? "rotate-45" : ""}`}
        />
      </button>
      {/* No ``accept``: a phone greys out a file a site sent with a wrong type */}
      <input
        ref={(el) => {
          inputs.current.files = el;
        }}
        type="file"
        multiple
        tabIndex={-1}
        aria-label="Fichiers à joindre"
        className="hidden"
        onChange={(e) => picked(e)}
      />
      <input
        ref={(el) => {
          inputs.current.photos = el;
        }}
        type="file"
        accept="image/*"
        multiple
        tabIndex={-1}
        aria-label="Photos à joindre"
        className="hidden"
        onChange={(e) => picked(e)}
      />
      <input
        ref={(el) => {
          inputs.current.camera = el;
        }}
        type="file"
        accept="image/*"
        capture="environment"
        tabIndex={-1}
        aria-label="Photo à joindre"
        className="hidden"
        onChange={(e) => picked(e, true)}
      />
      {ways && (
        <div
          ref={list}
          role="menu"
          aria-label="Ajouter"
          className="absolute bottom-13 left-0 z-10 w-72 origin-bottom-left rounded-2xl border border-slate-200 bg-white p-1.5 shadow-xl transition duration-150 motion-reduce:transition-none starting:translate-y-1 starting:scale-95 starting:opacity-0"
        >
          {ways.map((w) => (
            <button
              key={w.way}
              type="button"
              role="menuitem"
              aria-label={w.label}
              onClick={() => {
                close();
                inputs.current[w.way]?.click();
              }}
              className="flex w-full items-center gap-3 rounded-xl p-2 text-left hover:bg-slate-100 focus-visible:bg-slate-100 focus-visible:outline-none"
            >
              <span
                className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${w.colour}`}
              >
                <Icon name={w.icon} className="h-5 w-5" />
              </span>
              <span className="min-w-0">
                <span className="block text-[15px] font-medium text-slate-900">
                  {w.label}
                </span>
                <span className="block text-[13px] text-slate-600">
                  {w.hint}
                </span>
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** What is joined, above the question being written. */
export function JoinedFiles({
  joined,
  sending,
  hint,
  problem,
  onRemove,
}: {
  joined: Joined[];
  sending: boolean;
  hint: string | null;
  problem: string | null;
  onRemove: (one: Joined) => void;
}) {
  if (joined.length === 0 && !problem) return null;
  return (
    <div className="space-y-1.5 px-3 pt-3">
      {joined.length > 0 && (
        <ul aria-label="Fichiers joints" className="flex flex-wrap gap-2">
          {joined.map((one) => {
            const name = joinedName(one);
            return (
              <li
                key={one.files[0].name + one.files[0].size}
                className="flex max-w-full items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 pl-3 text-sm text-slate-900"
              >
                <Icon
                  name={isPhoto(one.files[0]) ? "camera" : "documents"}
                  className="h-5 w-5 shrink-0 text-slate-500"
                />
                <span className="truncate">{name}</span>
                <button
                  type="button"
                  aria-label={`Retirer ${name}`}
                  title="Retirer"
                  disabled={sending}
                  onClick={() => onRemove(one)}
                  className="grid h-10 w-10 shrink-0 place-items-center rounded-xl text-slate-500 hover:text-slate-900 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-navy disabled:opacity-40"
                >
                  <Icon name="close" className="h-4 w-4" />
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {sending ? (
        <p
          role="status"
          className="flex items-center gap-2 px-1 text-[13px] text-slate-600"
        >
          <Spinner />
          Envoi…
        </p>
      ) : (problem ?? hint) ? (
        <p
          role={problem ? "alert" : undefined}
          className={`px-1 text-[13px] ${problem ? "text-red-700" : "text-slate-600"}`}
        >
          {problem ?? hint}
        </p>
      ) : null}
    </div>
  );
}
