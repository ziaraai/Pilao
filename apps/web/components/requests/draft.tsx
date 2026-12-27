"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";

import { BIG, Choice, Panel, TYPED } from "@/components/requests/panel";
import { PriorityPicker } from "@/components/requests/priorities";
import { Understood } from "@/components/requests/understood";
import { Alert, Button, Field, Input } from "@/components/ui";
import { useAction } from "@/lib/hooks";
import { linkApi } from "@/lib/link-api";
import {
  KINDS,
  type Person,
  needMissing,
  personErrors,
  requestApi,
} from "@/lib/requests";
import type { ClientRequest, RequestAccess, RequestNeed } from "@/lib/types";

const EMPTY: RequestNeed = {
  trade: null,
  title: "Votre demande",
  postal_code: null,
  city: null,
  surface_m2: null,
  details: [],
  schedule: null,
  starts_on: null,
  services: [{ label: "", times: 1, per: "once" }],
  question: null,
  answer: null,
};

/** The request read again by its client, then sent with a code received by e-mail. */
export function Draft({
  token,
  request,
  onDone,
}: {
  token: string;
  request: ClientRequest;
  onDone: (next: ClientRequest) => void;
}) {
  const [need, setNeed] = useState(request.need ?? EMPTY);
  const [priorities, setPriorities] = useState(request.priorities);
  const [person, setPerson] = useState<Person>({
    kind: request.kind,
    name: request.name ?? "",
    email: request.email ?? "",
    phone: request.phone ?? "",
    address: request.address_line ?? "",
  });
  const [trades, setTrades] = useState<RequestAccess["trades"]>([]);
  const [asked, setAsked] = useState(false);
  const [coding, setCoding] = useState(request.code_sent);
  const action = useAction();
  const missing = needMissing(need);
  const errors = personErrors(person);
  const incomplete = missing.length > 0 || Object.keys(errors).length > 0;

  useEffect(() => {
    linkApi<RequestAccess>("/client-requests/access")
      .then((a) => setTrades(a.trades))
      .catch(() => undefined); // the reading's own trade is kept
  }, []);

  const sendCode = () =>
    action.run(() =>
      requestApi(token, "/code", {
        json: {
          need: {
            ...need,
            services: need.services.filter((s) => s.label.trim()),
          },
          priorities,
          kind: person.kind,
          name: person.name.trim(),
          email: person.email.trim(),
          phone: person.phone.trim() || null,
          address_line: person.address.trim() || null,
        },
      }),
    );

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setAsked(true);
    if (incomplete) return;
    if (await sendCode()) {
      setCoding(true);
      window.scrollTo({ top: 0 });
    }
  }

  if (coding)
    return (
      <Code
        token={token}
        email={person.email}
        again={sendCode}
        sending={action.busy}
        problem={action.error}
        onBack={() => setCoding(false)}
        onDone={onDone}
      />
    );

  const person_ = (key: "name" | "email" | "phone" | "address") => ({
    id: `request-${key}`,
    className: TYPED,
    maxLength: 200,
    value: person[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) =>
      setPerson({ ...person, [key]: e.target.value }),
  });
  const kinds = KINDS.filter(
    (k) => k.key !== "individual" || request.individuals,
  );

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <h1 className="text-2xl font-bold text-balance">Relisez votre demande</h1>
      {request.error && <Alert tone="warning">{request.error}</Alert>}
      <details className="rounded-xl bg-white px-5 py-3 text-sm ring-1 ring-slate-200">
        <summary className="min-h-8 cursor-pointer font-semibold">
          Votre texte
          {request.files.length > 0 &&
            ` et ${request.files.length} fichier${request.files.length > 1 ? "s" : ""}`}
        </summary>
        <p className="mt-2 whitespace-pre-line text-slate-700">
          {request.text}
        </p>
        {request.files.length > 0 && (
          <p className="mt-2 text-slate-600">
            {request.files.map((f) => f.name).join(", ")}
          </p>
        )}
      </details>
      <Understood need={need} onChange={setNeed} trades={trades} />
      <Panel
        title="Qu'est-ce qui compte le plus pour vous ?"
        hint="Touchez dans l'ordre, trois choix au plus. Les devis seront classés selon ces choix ; vous pourrez en changer."
      >
        <PriorityPicker value={priorities} onChange={setPriorities} />
      </Panel>
      <Panel
        title="Qui êtes-vous ?"
        hint="Les entreprises voient votre nom et votre ville. Votre e-mail, votre téléphone et votre adresse ne vont qu'à celle dont vous acceptez le devis ; l'e-mail aussi à celle à qui vous posez une question."
      >
        <div className="space-y-4">
          <div>
            <div
              role="group"
              aria-label="Vous êtes"
              className="flex flex-wrap gap-2"
            >
              {kinds.map((k) => (
                <Choice
                  key={k.key}
                  on={person.kind === k.key}
                  onClick={() => setPerson({ ...person, kind: k.key })}
                >
                  {k.label}
                </Choice>
              ))}
            </div>
            {asked && errors.kind && (
              <p className="mt-1 text-xs text-red-700" role="alert">
                {errors.kind}
              </p>
            )}
          </div>
          <Field
            label={
              person.kind === "individual"
                ? "Votre nom"
                : "Nom de l'entreprise ou de l'établissement"
            }
            htmlFor="request-name"
            error={asked ? errors.name : null}
          >
            <Input
              {...person_("name")}
              autoComplete={
                person.kind === "individual" ? "name" : "organization"
              }
            />
          </Field>
          <Field
            label="Votre e-mail"
            htmlFor="request-email"
            hint="Pilao y envoie un code, puis vous prévient des devis."
            error={asked ? errors.email : null}
          >
            <Input {...person_("email")} type="email" autoComplete="email" />
          </Field>
          <Field
            label="Votre téléphone (facultatif)"
            htmlFor="request-phone"
            error={asked ? errors.phone : null}
          >
            <Input {...person_("phone")} type="tel" autoComplete="tel" />
          </Field>
          <Field label="Adresse du lieu (facultatif)" htmlFor="request-address">
            <Input {...person_("address")} autoComplete="street-address" />
          </Field>
        </div>
      </Panel>
      {asked && incomplete && (
        <Alert tone="warning">
          {missing.length
            ? "Complétez les lignes en jaune : le métier, le lieu et le travail à faire."
            : "Il manque une information sur vous."}
        </Alert>
      )}
      {action.error && <Alert tone="danger">{action.error}</Alert>}
      <Button type="submit" busy={action.busy} className={BIG}>
        Recevoir mon code
      </Button>
      <p className="text-center text-sm text-slate-600">
        Rien ne part avant votre code. Gratuit, cinq devis au plus.
      </p>
    </form>
  );
}

/** The six digits: only the owner of the address sends a request in its name. */
function Code({
  token,
  email,
  again,
  sending,
  problem,
  onBack,
  onDone,
}: {
  token: string;
  email: string;
  again: () => Promise<unknown>;
  sending: boolean;
  problem: string | null;
  onBack: () => void;
  onDone: (next: ClientRequest) => void;
}) {
  const [code, setCode] = useState("");
  const [resent, setResent] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  const action = useAction();
  useEffect(() => field.current?.focus(), []);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const next = await action.run(() =>
      requestApi(token, "/confirm", { json: { code } }),
    );
    if (next) {
      onDone(next);
      window.scrollTo({ top: 0 });
    } else setCode("");
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <Panel>
        <h1 className="text-xl font-bold">Votre code</h1>
        <p className="mt-2 text-slate-700">
          Pilao a envoyé six chiffres à{" "}
          <strong className="[overflow-wrap:anywhere]">{email}</strong>.
          Écrivez-les ici : votre demande part aussitôt.
        </p>
        <Input
          ref={field}
          className="mt-4 min-h-14 text-center text-2xl font-semibold tracking-[0.4em]"
          aria-label="Code reçu par e-mail"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={7}
          value={code}
          onChange={(e) => setCode(e.target.value.replace(/[^\d ]/g, ""))}
        />
        {(action.error ?? problem) && (
          <div className="mt-3">
            <Alert tone="danger">{action.error ?? problem}</Alert>
          </div>
        )}
        {resent && !problem && !action.error && (
          <div className="mt-3">
            <Alert tone="ok">Un nouveau code vient de partir.</Alert>
          </div>
        )}
        <Button
          type="submit"
          busy={action.busy}
          disabled={code.replace(/\D/g, "").length !== 6}
          className={`mt-4 ${BIG}`}
        >
          Envoyer ma demande
        </Button>
        <div className="mt-2 grid grid-cols-2 gap-1">
          <Button
            type="button"
            variant="ghost"
            className="min-h-11"
            busy={sending}
            onClick={async () => {
              setResent(false);
              setResent(Boolean(await again()));
            }}
          >
            Renvoyer le code
          </Button>
          <Button
            type="button"
            variant="ghost"
            className="min-h-11"
            onClick={onBack}
          >
            Modifier
          </Button>
        </div>
        <p className="mt-2 text-center text-xs text-slate-500">
          Rien reçu ? Regardez dans les indésirables. Le code est valable 20
          minutes.
        </p>
      </Panel>
    </form>
  );
}
