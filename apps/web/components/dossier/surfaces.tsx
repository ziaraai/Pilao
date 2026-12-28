"use client";

import { useState } from "react";

import { useQuestion } from "@/components/dialog";
import { PaidButton } from "@/components/paid-button";
import {
  Alert,
  Button,
  Card,
  Field,
  Input,
  Select,
  tableHead,
  tableRow,
} from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { decimalText } from "@/lib/prices";
import {
  AREA_ERROR,
  areaInput,
  confirmReread,
  kindOptions,
  kindValue,
  lineOptions,
  MAX_ZONES,
  PASSES_ERROR,
  passesInput,
  RATE_ERROR,
  rateInput,
  saveQueue,
  surfacesSummary,
  zoneFromForm,
  type ZoneForm,
  zonesBySite,
  zoneSource,
} from "@/lib/surfaces";
import type { Prices, SurfaceLine, Zone } from "@/lib/types";

/**
 * « Heures estimées » (ADR-062): the surfaces and the frequencies read in the DCE, divided by
 * the company's own cadences. Pilao proposes the hours of each price line; nothing is written
 * in the prices without a click. Every zone can be corrected, removed or added by hand.
 */
export function SurfacesCard({
  bidId,
  prices,
  onChanged,
  reload,
}: {
  bidId: string;
  prices: Prices;
  onChanged: (p: Prices) => void;
  reload: () => void;
}) {
  const { surfaces, cadences } = prices;
  const [zones, setZones] = useState(surfaces.zones);
  const [seen, setSeen] = useState(surfaces.zones);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [ask, question] = useQuestion();
  const act = useAction();
  if (surfaces.zones !== seen && !saving && !saveError) {
    // the server's table, unless corrections are still on their way to it
    setSeen(surfaces.zones);
    setZones(surfaces.zones);
  }
  const [push] = useState(() =>
    saveQueue(
      (next: Zone[]) =>
        api<Prices>(`/bids/${bidId}/surfaces`, {
          method: "PUT",
          json: { zones: next },
        }),
      {
        done: (answer) => {
          setSaving(false);
          setSaveError(null);
          onChanged(answer);
          reload(); // drops an older answer still on its way
        },
        failed: (error) => {
          setSaving(false);
          setSaveError(errorMessage(error));
        },
      },
    ),
  );

  function change(next: Zone[]) {
    setZones(next);
    setSaving(true);
    push(next);
  }

  async function askRead() {
    const lost = confirmReread(zones);
    if (!lost) return read();
    ask({
      title: "Lire les surfaces de nouveau ?",
      confirmLabel: "Lire de nouveau",
      danger: false,
      text: lost,
      onConfirm: read,
    });
  }

  async function read() {
    const next = await act.run(() =>
      api<Prices>(`/bids/${bidId}/surfaces/read`, { method: "POST" }),
    );
    if (next) {
      setSaveError(null);
      onChanged(next);
      reload(); // start following the reading
    }
  }

  async function takeAll() {
    const next = await act.run(() =>
      api<Prices>(`/bids/${bidId}/surfaces/apply`, { method: "POST" }),
    );
    if (next) {
      onChanged(next);
      reload();
    }
  }

  const reading = surfaces.status === "reading";
  const wasRead = zones.some((z) => z.file);
  const readLabel =
    surfaces.status === "error"
      ? "Relancer la lecture"
      : wasRead
        ? "Relire les surfaces"
        : "Lire les surfaces";

  return (
    <Card title="Heures estimées" color="brand" id="heures-estimees">
      <div className="space-y-4">
        {!zones.length && !reading && (
          <p className="text-sm text-slate-700">
            Pilao lit dans le DCE les surfaces à nettoyer et leur fréquence,
            puis calcule les heures avec vos cadences (m² par heure). Vous
            vérifiez, vous corrigez, et vous reprenez les heures qui vous
            conviennent.
          </p>
        )}
        {reading && (
          <p role="status" className="text-sm text-slate-700">
            Lecture des surfaces en cours…
          </p>
        )}
        {surfaces.status === "error" && (
          <Alert tone="danger">{surfaces.error}</Alert>
        )}
        {!reading && surfaces.outdated && (
          <Alert tone="warning">
            Le DCE a changé depuis cette lecture : relisez les surfaces.
          </Alert>
        )}
        {!reading &&
          surfaces.warnings.map((w) => (
            <Alert key={w} tone="warning">
              {w}
            </Alert>
          ))}
        {!reading && zones.length > 0 && (
          <>
            <p className="text-sm font-semibold text-slate-900">
              {surfacesSummary(surfaces)}
            </p>
            {surfaces.missing_cadences.length > 0 && (
              <MissingCadences
                key={surfaces.missing_cadences.join("|")}
                kinds={surfaces.missing_cadences}
                onSaved={reload}
              />
            )}
            <ZonesTable
              zones={zones}
              kinds={kindOptions(cadences, zones)}
              lines={surfaces.lines}
              onChange={change}
            />
          </>
        )}
        {saveError && (
          <div className="space-y-2">
            <Alert tone="danger">{saveError}</Alert>
            <Button
              variant="secondary"
              busy={saving}
              onClick={() => change(zones)}
            >
              Réessayer d&apos;enregistrer
            </Button>
          </div>
        )}
        {adding && !reading && (
          <AddZone
            kinds={kindOptions(cadences, zones)}
            lines={surfaces.lines}
            sites={zonesBySite(zones).map((g) => g.site)}
            onAdd={(zone) => {
              change([...zones, zone]);
              setAdding(false);
            }}
            onCancel={() => setAdding(false)}
          />
        )}
        {!reading && (
          <div className="flex flex-wrap items-start gap-3">
            {surfaces.to_fill > 0 && (
              <Button busy={act.busy} disabled={saving} onClick={takeAll}>
                Reprendre toutes les heures ({surfaces.to_fill}{" "}
                {surfaces.to_fill > 1 ? "lignes" : "ligne"})
              </Button>
            )}
            <PaidButton
              action="surface_read"
              label={readLabel}
              variant={zones.length ? "secondary" : "primary"}
              busy={act.busy}
              disabled={saving}
              onClick={askRead}
            />
            {!adding && zones.length < MAX_ZONES && (
              <Button variant="secondary" onClick={() => setAdding(true)}>
                Ajouter une zone à la main
              </Button>
            )}
          </div>
        )}
        {!reading && surfaces.to_fill > 0 && (
          <p className="text-xs text-slate-600">
            Seules les lignes vides sont remplies : vos heures et vos prix déjà
            saisis restent.
          </p>
        )}
        {act.error && <Alert tone="danger">{act.error}</Alert>}
      </div>
      {question}
    </Card>
  );
}

/** The types of rooms of this DCE without a cadence: typed here, kept in the Profil. */
function MissingCadences({
  kinds,
  onSaved,
}: {
  kinds: string[];
  onSaved: () => void;
}) {
  const [rates, setRates] = useState<Record<string, string>>({});
  const [bad, setBad] = useState<string | null>(null);
  const save = useAction();

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const typed = kinds.filter((k) => (rates[k] ?? "").trim());
    if (!typed.length || typed.some((k) => rateInput(rates[k]) === null)) {
      setBad(RATE_ERROR);
      return;
    }
    setBad(null);
    const next = await save.run(() =>
      api("/profile/cadences", {
        method: "POST",
        json: {
          cadences: typed.map((name) => ({
            name,
            m2_per_hour: rateInput(rates[name]),
          })),
        },
      }),
    );
    if (next) onSaved();
  }

  return (
    <form
      onSubmit={onSubmit}
      noValidate
      className="space-y-3 rounded-md bg-amber-50 p-3 ring-1 ring-inset ring-amber-200"
    >
      <p className="text-sm font-semibold text-amber-900">Cadences à saisir</p>
      <p className="text-xs text-amber-900">
        Combien de m² une personne nettoie en une heure dans ces locaux. Vos
        cadences sont gardées dans votre Profil pour les prochains dossiers.
      </p>
      <ul className="grid gap-2 sm:grid-cols-2">
        {kinds.map((kind, i) => (
          <li key={kind} className="flex items-center justify-between gap-2">
            <label htmlFor={`cadence-${i}`} className="text-sm text-slate-900">
              {kind}
            </label>
            <Input
              id={`cadence-${i}`}
              inputMode="decimal"
              placeholder="m²/h"
              className="w-28 shrink-0 text-right"
              value={rates[kind] ?? ""}
              onChange={(e) => setRates({ ...rates, [kind]: e.target.value })}
            />
          </li>
        ))}
      </ul>
      {(bad || save.error) && <Alert tone="danger">{bad ?? save.error}</Alert>}
      <Button type="submit" busy={save.busy}>
        Enregistrer ces cadences
      </Button>
    </form>
  );
}

type Kinds = { mine: string[]; others: string[] };

function KindOptions({ kinds }: { kinds: Kinds }) {
  return (
    <>
      <option value="">À choisir</option>
      {kinds.mine.length > 0 && (
        <optgroup label="Mes cadences">
          {kinds.mine.map((name) => (
            <option key={name}>{name}</option>
          ))}
        </optgroup>
      )}
      <optgroup label="Autres types">
        {kinds.others.map((name) => (
          <option key={name}>{name}</option>
        ))}
      </optgroup>
    </>
  );
}

function ZonesTable({
  zones,
  kinds,
  lines,
  onChange,
}: {
  zones: Zone[];
  kinds: Kinds;
  lines: SurfaceLine[];
  onChange: (zones: Zone[]) => void;
}) {
  const groups = zonesBySite(zones);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const set = (id: string, patch: Partial<Zone>) =>
    onChange(zones.map((z) => (z.id === id ? { ...z, ...patch } : z)));

  return (
    <div className="space-y-2">
      {groups.map(({ site, zones: list }) => {
        const shown = open[site] ?? groups.length === 1;
        return (
          <section
            key={site}
            aria-label={site || "Zones"}
            className="rounded-md ring-1 ring-inset ring-slate-200"
          >
            {(site || groups.length > 1) && (
              <button
                type="button"
                aria-expanded={shown}
                onClick={() => setOpen({ ...open, [site]: !shown })}
                className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm font-semibold text-slate-900 hover:bg-slate-50"
              >
                <span>
                  {site || "Site non précisé"}{" "}
                  <span className="font-normal text-slate-600">
                    ({list.length} {list.length > 1 ? "zones" : "zone"})
                  </span>
                </span>
                <span aria-hidden="true">{shown ? "▴" : "▾"}</span>
              </button>
            )}
            {shown && (
              <div className="relative overflow-x-auto">
                <table className="w-full min-w-[52rem] text-sm">
                  <thead>
                    <tr className={tableHead}>
                      <th className="px-2 py-2 text-left">Local</th>
                      <th className="px-2 py-2 text-left">Type de local</th>
                      <th className="px-2 py-2 text-right">Surface (m²)</th>
                      <th className="px-2 py-2 text-right">Passages par an</th>
                      <th className="px-2 py-2 text-left">Ligne de prix</th>
                      <th className="px-2 py-2">
                        <span className="sr-only">Retirer</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {list.map((z) => (
                      <tr key={z.id} className={tableRow}>
                        <td className="px-2 py-2 align-top">
                          <span className="font-medium text-slate-900">
                            {z.room}
                          </span>
                          <span className="block text-xs text-slate-600">
                            {[z.frequency, zoneSource(z)]
                              .filter(Boolean)
                              .join(" · ")}
                          </span>
                        </td>
                        <td className="px-2 py-2 align-top">
                          <Select
                            aria-label={`Type de local : ${z.room}`}
                            value={kindValue(kinds, z.kind)}
                            onChange={(e) =>
                              set(z.id, { kind: e.target.value })
                            }
                          >
                            <KindOptions kinds={kinds} />
                          </Select>
                        </td>
                        <td className="px-2 py-2 text-right align-top">
                          <NumberCell
                            key={`area:${z.area}`}
                            label={`Surface : ${z.room}`}
                            value={z.area}
                            read={areaInput}
                            error={AREA_ERROR}
                            onSave={(area) => set(z.id, { area })}
                          />
                        </td>
                        <td className="px-2 py-2 text-right align-top">
                          <NumberCell
                            key={`passes:${z.passes}`}
                            label={`Passages par an : ${z.room}`}
                            value={z.passes}
                            read={passesInput}
                            error={PASSES_ERROR}
                            onSave={(passes) => set(z.id, { passes })}
                          />
                        </td>
                        <td className="px-2 py-2 align-top">
                          <Select
                            aria-label={`Ligne de prix : ${z.room}`}
                            className="max-w-64"
                            value={z.line ?? ""}
                            onChange={(e) =>
                              set(z.id, { line: e.target.value || null })
                            }
                          >
                            <option value="">Aucune</option>
                            {lineOptions(lines, z.line).map(([ref, text]) => (
                              <option key={ref} value={ref}>
                                {text}
                              </option>
                            ))}
                          </Select>
                        </td>
                        <td className="px-2 py-2 text-right align-top">
                          <Button
                            variant="secondary"
                            aria-label={`Retirer la zone ${z.room}`}
                            onClick={() =>
                              onChange(zones.filter((o) => o.id !== z.id))
                            }
                          >
                            Retirer
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}

/** A figure of the table, saved when the field is left. */
function NumberCell({
  label,
  value,
  read,
  error,
  onSave,
}: {
  label: string;
  value: string | null;
  read: (text: string) => string | null | "invalid";
  error: string;
  onSave: (value: string | null) => void;
}) {
  const [text, setText] = useState(decimalText(value));
  const [bad, setBad] = useState(false);
  return (
    <>
      <Input
        aria-label={label}
        aria-invalid={bad || undefined}
        inputMode="decimal"
        className="ml-auto w-24 text-right"
        placeholder="à saisir"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => {
          const next = read(text);
          setBad(next === "invalid");
          if (next === "invalid") return;
          const same =
            next === null || value === null
              ? next === value
              : Number(next) === Number(value);
          if (!same) onSave(next);
        }}
      />
      {bad && (
        <span className="mt-1 block max-w-40 text-xs text-red-700">
          {error}
        </span>
      )}
    </>
  );
}

const EMPTY_ZONE: ZoneForm = {
  site: "",
  room: "",
  kind: "",
  area: "",
  passes: "",
  line: "",
};

function AddZone({
  kinds,
  lines,
  sites,
  onAdd,
  onCancel,
}: {
  kinds: Kinds;
  lines: SurfaceLine[];
  sites: string[];
  onAdd: (zone: Zone) => void;
  onCancel: () => void;
}) {
  const [form, setForm] = useState(EMPTY_ZONE);
  const [error, setError] = useState<string | null>(null);
  const field = (key: keyof ZoneForm) => ({
    id: `zone-${key}`,
    value: form[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setForm({ ...form, [key]: e.target.value }),
  });
  return (
    <form
      noValidate
      className="space-y-3 rounded-md bg-slate-50 p-3"
      onSubmit={(e) => {
        e.preventDefault();
        const zone = zoneFromForm(form, crypto.randomUUID());
        if (typeof zone === "string") setError(zone);
        else onAdd(zone);
      }}
    >
      <p className="text-sm font-semibold text-slate-900">Ajouter une zone</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Site (facultatif)" htmlFor="zone-site">
          <Input {...field("site")} list="zone-sites" maxLength={200} />
          <datalist id="zone-sites">
            {sites.filter(Boolean).map((s) => (
              <option key={s} value={s} />
            ))}
          </datalist>
        </Field>
        <Field label="Local ou zone" htmlFor="zone-room">
          <Input {...field("room")} maxLength={200} placeholder="ex. Hall" />
        </Field>
        <Field label="Type de local" htmlFor="zone-kind">
          <Select {...field("kind")}>
            <KindOptions kinds={kinds} />
          </Select>
        </Field>
        <Field label="Surface (m²)" htmlFor="zone-area">
          <Input {...field("area")} inputMode="decimal" />
        </Field>
        <Field
          label="Passages par an"
          htmlFor="zone-passes"
          hint="260 pour 5 fois par semaine, 52 pour une fois, 12 par mois."
        >
          <Input {...field("passes")} inputMode="decimal" />
        </Field>
        <Field label="Ligne de prix" htmlFor="zone-line">
          <Select {...field("line")}>
            <option value="">Aucune</option>
            {lineOptions(lines, null).map(([ref, text]) => (
              <option key={ref} value={ref}>
                {text}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      {error && <Alert tone="danger">{error}</Alert>}
      <div className="flex flex-wrap gap-3">
        <Button type="submit">Ajouter la zone</Button>
        <Button type="button" variant="secondary" onClick={onCancel}>
          Annuler
        </Button>
      </div>
    </form>
  );
}
