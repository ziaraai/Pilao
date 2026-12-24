"use client";

import { useEffect, useRef, useState } from "react";

import { RoundButton } from "@/components/assistant/parts";
import { Icon } from "@/components/icon";
import { Spinner } from "@/components/ui";
import { type Joined, joinedName } from "@/lib/assistant-files";
import { isPhoto, numbered } from "@/lib/photos";

const CHOICE =
  "flex min-h-11 w-full items-center gap-3 rounded-xl px-3 text-left text-[15px] text-slate-900 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-brand-navy";

/** « + »: a file, or on a phone a photo taken now. */
export function JoinButton({
  onFiles,
  disabled,
}: {
  onFiles: (files: File[]) => void;
  disabled: boolean;
}) {
  const files = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const shots = useRef(0);
  const [menu, setMenu] = useState(false);

  useEffect(() => {
    if (!menu) return;
    const away = (e: Event) => {
      if (!box.current?.contains(e.target as Node)) setMenu(false);
    };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [menu]);

  function picked(e: React.ChangeEvent<HTMLInputElement>, taken = false) {
    const found = Array.from(e.target.files ?? []);
    e.target.value = ""; // the same file can be picked again
    onFiles(taken ? numbered(found, shots.current) : found);
    if (taken) shots.current += found.length;
  }

  function choose(input: React.RefObject<HTMLInputElement | null>) {
    setMenu(false);
    input.current?.click();
  }

  return (
    <div
      ref={box}
      className="relative"
      onKeyDown={(e) => {
        if (e.key !== "Escape" || !menu) return;
        e.stopPropagation(); // the menu closes, not the assistant
        setMenu(false);
      }}
    >
      {/* No ``accept``: a phone greys out a file a site sent with a wrong type */}
      <input
        ref={files}
        type="file"
        multiple
        tabIndex={-1}
        aria-label="Fichiers à joindre"
        className="hidden"
        onChange={(e) => picked(e)}
      />
      <input
        ref={camera}
        type="file"
        accept="image/*"
        capture="environment"
        tabIndex={-1}
        aria-label="Photo à joindre"
        className="hidden"
        onChange={(e) => picked(e, true)}
      />
      <RoundButton
        icon="plus"
        label="Joindre un devis"
        disabled={disabled}
        onClick={() => {
          if (window.matchMedia("(pointer: coarse)").matches) setMenu(!menu);
          else choose(files);
        }}
      />
      {menu && (
        <div className="absolute bottom-13 left-0 z-10 w-60 rounded-2xl border border-slate-200 bg-white p-1.5 shadow-lg">
          <button
            type="button"
            className={CHOICE}
            onClick={() => choose(camera)}
          >
            <Icon name="camera" className="h-5 w-5 text-slate-500" />
            Prendre une photo
          </button>
          <button
            type="button"
            className={CHOICE}
            onClick={() => choose(files)}
          >
            <Icon name="documents" className="h-5 w-5 text-slate-500" />
            Choisir un fichier
          </button>
        </div>
      )}
    </div>
  );
}

/** What is joined, above the question being written. */
export function JoinedFiles({
  joined,
  sending,
  cost,
  problem,
  onRemove,
}: {
  joined: Joined[];
  sending: boolean;
  cost: string | null;
  problem: string | null;
  onRemove: (one: Joined) => void;
}) {
  if (joined.length === 0 && !problem) return null;
  return (
    <div className="space-y-1.5 px-3 pt-3">
      {joined.length > 0 && (
        <ul aria-label="Devis joints" className="flex flex-wrap gap-2">
          {joined.map((one) => {
            const name = joinedName(one);
            return (
              <li
                key={one.files[0].name + one.files[0].size}
                className="flex max-w-full items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 pl-3 text-sm text-slate-900"
              >
                <Icon
                  name={isPhoto(one.files[0]) ? "camera" : "quotes"}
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
          Envoi du devis…
        </p>
      ) : problem ? (
        <p role="alert" className="px-1 text-[13px] text-red-700">
          {problem}
        </p>
      ) : (
        cost && <p className="px-1 text-[13px] text-slate-600">{cost}</p>
      )}
    </div>
  );
}
