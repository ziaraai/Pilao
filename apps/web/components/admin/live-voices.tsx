"use client";

import { useEffect, useRef, useState } from "react";

import { Icon } from "@/components/icon";
import { Alert, Button, Field, Input, Loading, Select } from "@/components/ui";
import { useAdminApi } from "@/lib/admin-auth";
import { voiceDetail } from "@/lib/settings";
import type {
  AdminLive,
  AdminLiveVoice,
  AdminLiveVoices,
  LiveEagerness,
} from "@/lib/types";

/** What the operator wants of Pilao's voice; it is kept when the trial works (ADR-076). */
export type LiveChoice = {
  voice: Pick<AdminLiveVoice, "id" | "owner" | "name"> | null; // null: Pilao finds one
  language: string;
  speed: number;
  eagerness: LiveEagerness;
};

export function choiceOf(live: AdminLive): LiveChoice {
  return {
    voice: live.voice_id
      ? { id: live.voice_id, owner: "", name: live.voice ?? "Voix" }
      : null,
    language: live.language,
    speed: live.speed,
    eagerness: live.eagerness,
  };
}

const SPEEDS = [
  [0.8, "Très lente"],
  [0.9, "Lente"],
  [1, "Normale"],
  [1.1, "Rapide"],
  [1.2, "Très rapide"],
] as const;

/** The language, the voice (listened to first), how fast it speaks and answers. */
export function LiveVoices({
  live,
  choice,
  onChange,
}: {
  live: AdminLive;
  choice: LiveChoice;
  onChange: (choice: LiveChoice) => void;
}) {
  const [listed, setListed] = useState(false);
  const set = (part: Partial<LiveChoice>) => onChange({ ...choice, ...part });

  return (
    <fieldset className="space-y-4 rounded-lg border border-slate-200 p-4">
      <legend className="px-1 text-sm font-semibold text-brand-navy">
        La voix de Pilao
      </legend>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Langue" htmlFor="live-language">
          <Select
            id="live-language"
            value={choice.language}
            onChange={(e) => set({ language: e.target.value, voice: null })}
          >
            {Object.entries(live.languages).map(([code, label]) => (
              <option key={code} value={code}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Vitesse" htmlFor="live-speed">
          <Select
            id="live-speed"
            value={choice.speed}
            onChange={(e) => set({ speed: Number(e.target.value) })}
          >
            {SPEEDS.map(([speed, label]) => (
              <option key={speed} value={speed}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Pilao répond" htmlFor="live-eagerness">
          <Select
            id="live-eagerness"
            value={choice.eagerness}
            onChange={(e) =>
              set({ eagerness: e.target.value as LiveEagerness })
            }
          >
            <option value="eager">Dès que vous vous taisez</option>
            <option value="normal">Après un court silence</option>
            <option value="patient">En vous laissant réfléchir</option>
          </Select>
        </Field>
      </div>
      {choice.language !== "fr" && (
        <p className="text-xs text-slate-600">
          À la voix, on parle à Pilao dans cette langue et il répond dans cette
          langue, pour toutes les entreprises. Par écrit, il reste en français.
        </p>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm">
          Voix :{" "}
          <strong className="font-semibold text-brand-navy">
            {choice.voice?.name ?? "choisie par Pilao dans cette langue"}
          </strong>
        </p>
        <Button
          type="button"
          variant="secondary"
          aria-expanded={listed}
          onClick={() => setListed(!listed)}
        >
          {listed ? "Fermer la liste" : "Écouter et choisir une voix"}
        </Button>
      </div>
      {listed && (
        <VoiceList
          // read again after a trial: the voice of the library is now one of the account
          key={`${choice.language} ${live.voice_id}`}
          language={choice.language}
          picked={choice.voice?.id ?? null}
          onPick={(voice) => set({ voice })}
        />
      )}
    </fieldset>
  );
}

function VoiceList({
  language,
  picked,
  onPick,
}: {
  language: string;
  picked: string | null;
  onPick: (voice: LiveChoice["voice"]) => void;
}) {
  const [gender, setGender] = useState("");
  const [typed, setTyped] = useState("");
  const [words, setWords] = useState("");
  const [page, setPage] = useState(0);
  const params = new URLSearchParams({
    language,
    gender,
    q: words,
    page: String(page),
  });
  const list = useAdminApi<AdminLiveVoices>(
    `/admin/settings/live/voices?${params}`,
  );
  const player = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  const [silent, setSilent] = useState<string | null>(null); // its sample cannot be read

  useEffect(() => {
    const wait = setTimeout(() => {
      setWords(typed.trim());
      setPage(0);
    }, 400);
    return () => clearTimeout(wait);
  }, [typed]);
  useEffect(() => () => player.current?.pause(), []);

  function listen(voice: AdminLiveVoice) {
    player.current?.pause();
    setSilent(null);
    if (playing === voice.id || !voice.sample) return setPlaying(null);
    const sound = new Audio(voice.sample);
    player.current = sound;
    setPlaying(voice.id);
    const over = (failed: boolean) => {
      if (player.current !== sound) return;
      setPlaying(null);
      if (failed) setSilent(voice.id);
    };
    sound.onended = () => over(false);
    sound.play().catch((err: Error) => over(err.name !== "AbortError"));
  }

  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Femme ou homme" htmlFor="live-gender">
          <Select
            id="live-gender"
            value={gender}
            onChange={(e) => {
              setGender(e.target.value);
              setPage(0);
            }}
          >
            <option value="">Toutes les voix</option>
            <option value="female">Femme</option>
            <option value="male">Homme</option>
          </Select>
        </Field>
        <div className="sm:col-span-2">
          <Field label="Rechercher une voix" htmlFor="live-search">
            <Input
              id="live-search"
              type="search"
              placeholder="Un nom, « calme », « énergique »…"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
            />
          </Field>
        </div>
      </div>
      {list.error && <Alert tone="danger">{list.error}</Alert>}
      {!list.data && !list.error && <Loading />}
      {list.data?.voices.length === 0 && (
        <p className="text-sm text-slate-600">Aucune voix trouvée.</p>
      )}
      <ul
        className="max-h-96 divide-y divide-slate-100 overflow-y-auto rounded-md border border-slate-200"
        aria-label="Voix proposées"
        hidden={!list.data?.voices.length}
      >
        {list.data?.voices.map((voice) => (
          <li key={voice.id} className="flex items-center gap-3 px-3 py-2">
            <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-3">
              <input
                type="radio"
                name="live-voice"
                className="mt-1 h-4 w-4 shrink-0"
                checked={picked === voice.id}
                onChange={() =>
                  onPick({ id: voice.id, owner: voice.owner, name: voice.name })
                }
              />
              <span className="min-w-0">
                <span className="block text-sm font-medium text-brand-navy">
                  {voice.name}
                  {voice.mine && (
                    <span className="ml-2 text-xs font-normal text-slate-600">
                      dans votre compte
                    </span>
                  )}
                </span>
                <span className="block text-xs text-slate-600">
                  {voiceDetail(voice)}
                </span>
                {voice.about && (
                  <span className="line-clamp-2 text-xs text-slate-500">
                    {voice.about}
                  </span>
                )}
                {silent === voice.id && (
                  <span role="status" className="block text-xs text-red-700">
                    L&apos;extrait ne se lit pas sur cet appareil.
                  </span>
                )}
              </span>
            </label>
            {voice.sample && (
              <Button
                type="button"
                variant="secondary"
                className="shrink-0"
                aria-label={
                  playing === voice.id
                    ? `Arrêter ${voice.name}`
                    : `Écouter ${voice.name}`
                }
                onClick={() => listen(voice)}
              >
                <Icon
                  name={playing === voice.id ? "stop" : "listen"}
                  className="h-4 w-4"
                />
                <span className="hidden sm:inline">
                  {playing === voice.id ? "Arrêter" : "Écouter"}
                </span>
              </Button>
            )}
          </li>
        ))}
      </ul>
      {(page > 0 || list.data?.more) && (
        <div className="flex gap-2">
          <Button
            type="button"
            variant="ghost"
            disabled={page === 0}
            onClick={() => setPage(page - 1)}
          >
            Voix précédentes
          </Button>
          <Button
            type="button"
            variant="ghost"
            disabled={!list.data?.more}
            onClick={() => setPage(page + 1)}
          >
            Voix suivantes
          </Button>
        </div>
      )}
    </div>
  );
}
