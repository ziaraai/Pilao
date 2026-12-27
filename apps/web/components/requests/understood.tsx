"use client";

import { type ReactNode, useState } from "react";

import { Choice, Panel, TYPED } from "@/components/requests/panel";
import { TownInput } from "@/components/requests/town-input";
import { Button, Field, Input, Select, Textarea } from "@/components/ui";
import { formatDate } from "@/lib/format";
import { PER, needMissing, placeText, serviceText } from "@/lib/requests";
import type { RequestNeed, RequestService } from "@/lib/types";

type Part =
  "trade" | "place" | "surface" | "services" | "details" | "schedule" | "start";

/** « Ce que Pilao a compris »: one line for each thing, corrected on the spot; what the
 * companies cannot do without is already open. */
export function Understood({
  need,
  onChange,
  trades,
}: {
  need: RequestNeed;
  onChange: (need: RequestNeed) => void;
  trades: { code: string; label: string }[];
}) {
  // what the first reading lacked stays open while it is being typed
  const [open, setOpen] = useState<Part[]>(() => needMissing(need));
  const set = (patch: Partial<RequestNeed>) => onChange({ ...need, ...patch });
  const missing = needMissing(need);
  const row = (part: Part, label: string, value: string | null) => ({
    part,
    label,
    value,
    open: open.includes(part),
    onToggle: () =>
      setOpen(
        open.includes(part) ? open.filter((p) => p !== part) : [...open, part],
      ),
  });

  return (
    <Panel
      title="Ce que Pilao a compris"
      hint="Corrigez ce qui n'est pas juste : les devis seront faits sur ces lignes."
    >
      <dl className="divide-y divide-slate-200 border-y border-slate-200">
        <Row
          {...row(
            "trade",
            "Métier",
            trades.find((t) => t.code === need.trade)?.label ?? null,
          )}
          missing={missing.includes("trade")}
        >
          <Field
            label="Quel travail cherchez-vous ?"
            htmlFor="request-trade"
            hint="Votre travail n'est pas dans la liste ? Pilao n'a pas encore d'entreprises pour lui."
          >
            <Select
              id="request-trade"
              className={TYPED}
              value={need.trade ?? ""}
              onChange={(e) => set({ trade: e.target.value || null })}
            >
              <option value="">Choisir…</option>
              {trades.map((t) => (
                <option key={t.code} value={t.code}>
                  {t.label}
                </option>
              ))}
            </Select>
          </Field>
        </Row>
        <Row
          {...row("place", "Lieu", placeText(need))}
          missing={missing.includes("place")}
        >
          <TownInput
            city={need.city}
            postalCode={need.postal_code}
            onPick={(t) =>
              set({
                city: t?.name ?? null,
                postal_code: t?.postal_code ?? null,
              })
            }
          />
        </Row>
        <Row
          {...row(
            "services",
            "Travaux",
            need.services.map(serviceText).join("\n"),
          )}
          missing={missing.includes("services")}
        >
          <Services
            services={need.services}
            onChange={(services) => set({ services })}
          />
        </Row>
        <Row
          {...row(
            "surface",
            "Surface",
            need.surface_m2
              ? `${need.surface_m2.toLocaleString("fr-FR")} m²`
              : null,
          )}
        >
          <Field label="Surface en m²" htmlFor="request-surface">
            <Input
              id="request-surface"
              className={TYPED}
              inputMode="numeric"
              value={need.surface_m2 ?? ""}
              onChange={(e) => {
                const n = Number(e.target.value.replace(/\D/g, ""));
                set({ surface_m2: n >= 1 && n <= 1_000_000 ? n : null });
              }}
            />
          </Field>
        </Row>
        <Row {...row("details", "Précisions", need.details.join("\n") || null)}>
          <Details
            details={need.details}
            onChange={(details) => set({ details })}
          />
        </Row>
        <Row {...row("schedule", "Horaires", need.schedule)}>
          <Field label="Quand peut-on venir ?" htmlFor="request-schedule">
            <Input
              id="request-schedule"
              className={TYPED}
              maxLength={200}
              placeholder="ex. le soir après 18 h, du lundi au vendredi"
              value={need.schedule ?? ""}
              onChange={(e) => set({ schedule: e.target.value || null })}
            />
          </Field>
        </Row>
        <Row
          {...row(
            "start",
            "Début",
            need.starts_on ? formatDate(need.starts_on) : null,
          )}
        >
          <Field label="À partir de quand ?" htmlFor="request-start">
            <Input
              id="request-start"
              type="date"
              className={TYPED}
              value={need.starts_on ?? ""}
              onChange={(e) => set({ starts_on: e.target.value || null })}
            />
          </Field>
        </Row>
      </dl>
      {need.question && (
        <Missing
          question={need.question}
          answer={need.answer}
          onAnswer={(answer) => set({ answer })}
        />
      )}
    </Panel>
  );
}

function Row({
  label,
  value,
  open,
  missing = false,
  onToggle,
  children,
}: {
  label: string;
  value: string | null;
  open: boolean;
  missing?: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <div className={`py-3 ${missing ? "-mx-5 bg-amber-50 px-5" : ""}`}>
      <div className="grid grid-cols-[6rem_minmax(0,1fr)_auto] items-baseline gap-3">
        <dt className="text-sm text-slate-600">{label}</dt>
        <dd className="whitespace-pre-line text-[15px] font-medium [overflow-wrap:anywhere]">
          {value || (
            <span
              className={
                missing ? "text-amber-900" : "font-normal text-slate-500"
              }
            >
              {missing ? "À compléter" : "Non précisé"}
            </span>
          )}
        </dd>
        {!(missing && open) && (
          <button
            type="button"
            className="-my-2 min-h-10 text-sm font-semibold text-brand-navy underline"
            aria-expanded={open}
            aria-label={`${open ? "Fermer" : "Modifier"} : ${label}`}
            onClick={onToggle}
          >
            {open ? "OK" : "Modifier"}
          </button>
        )}
      </div>
      {open && <div className="mt-3">{children}</div>}
    </div>
  );
}

function Services({
  services,
  onChange,
}: {
  services: RequestService[];
  onChange: (services: RequestService[]) => void;
}) {
  const set = (i: number, patch: Partial<RequestService>) =>
    onChange(services.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  return (
    <div className="space-y-3">
      {services.map((s, i) => {
        const most = PER.find((p) => p.key === s.per)?.most ?? 1;
        return (
          <div
            key={i}
            className="space-y-2 rounded-md bg-slate-50 p-3 ring-1 ring-inset ring-slate-200"
          >
            <Input
              className={TYPED}
              aria-label={`Travail ${i + 1}`}
              maxLength={150}
              value={s.label}
              placeholder="ex. Entretien des classes"
              onChange={(e) => set(i, { label: e.target.value })}
            />
            <div className="flex flex-wrap items-center gap-2">
              {s.per !== "once" && (
                <Input
                  className="min-h-12 w-20 text-base"
                  inputMode="numeric"
                  aria-label={`Nombre de fois du travail ${i + 1}`}
                  value={s.times}
                  onChange={(e) => {
                    const n = Number(e.target.value.replace(/\D/g, ""));
                    set(i, { times: Math.min(Math.max(n, 1), most) });
                  }}
                />
              )}
              {s.per !== "once" && <span className="text-sm">fois</span>}
              <Select
                className="min-h-12 w-auto flex-1 text-base"
                aria-label={`Rythme du travail ${i + 1}`}
                value={s.per}
                onChange={(e) =>
                  set(i, {
                    per: e.target.value as RequestService["per"],
                    times: 1,
                  })
                }
              >
                {PER.map((p) => (
                  <option key={p.key} value={p.key}>
                    {p.label}
                  </option>
                ))}
              </Select>
              {services.length > 1 && (
                <button
                  type="button"
                  className="min-h-10 text-sm text-red-700 underline"
                  aria-label={`Retirer le travail ${i + 1}`}
                  onClick={() => onChange(services.filter((_, j) => j !== i))}
                >
                  Retirer
                </button>
              )}
            </div>
          </div>
        );
      })}
      {services.length < 12 && (
        <Button
          type="button"
          variant="secondary"
          onClick={() =>
            onChange([...services, { label: "", times: 1, per: "once" }])
          }
        >
          Ajouter un travail
        </Button>
      )}
    </div>
  );
}

/** One detail by line: what is typed is kept as it is until the field is left. */
function Details({
  details,
  onChange,
}: {
  details: string[];
  onChange: (details: string[]) => void;
}) {
  const [typed, setTyped] = useState(details.join("\n"));
  return (
    <Field
      label="Ce que l'entreprise doit savoir"
      htmlFor="request-details"
      hint="Une précision par ligne."
    >
      <Textarea
        id="request-details"
        rows={4}
        className="text-base"
        value={typed}
        onChange={(e) => {
          setTyped(e.target.value);
          onChange(
            e.target.value
              .split("\n")
              .map((d) => d.trim())
              .filter(Boolean)
              .slice(0, 12),
          );
        }}
      />
    </Field>
  );
}

/** The one question Pilao asks: a choice, or a word. */
function Missing({
  question,
  answer,
  onAnswer,
}: {
  question: { text: string; choices: string[] };
  answer: string | null;
  onAnswer: (answer: string | null) => void;
}) {
  const offered = question.choices;
  return (
    <div className="mt-4 rounded-lg bg-[#dcfbf1] p-4 text-brand-navy">
      <p id="request-question" className="font-semibold">
        {question.text}
      </p>
      <div
        role="group"
        aria-labelledby="request-question"
        className="mt-3 flex flex-wrap gap-2"
      >
        {offered.map((c) => (
          <Choice
            key={c}
            on={answer === c}
            onClick={() => onAnswer(answer === c ? null : c)}
          >
            {c}
          </Choice>
        ))}
        {offered.length === 0 && (
          <Input
            aria-labelledby="request-question"
            className={TYPED}
            maxLength={200}
            value={answer ?? ""}
            onChange={(e) => onAnswer(e.target.value || null)}
          />
        )}
      </div>
    </div>
  );
}
