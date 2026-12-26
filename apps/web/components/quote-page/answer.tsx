"use client";

import { type FormEvent, useState } from "react";

import { SignaturePad } from "@/components/quote-page/signature-pad";
import { Alert, Button, Field, Input, Textarea } from "@/components/ui";
import { useAction } from "@/lib/hooks";
import {
  type Stroke,
  agreement,
  isSigned,
  quotePageApi,
} from "@/lib/quote-page";
import type { QuotePage } from "@/lib/types";

const BIG = "min-h-12 w-full text-base";
const TYPED = "min-h-12 text-base"; // 16 px: an iPhone does not zoom in on the field

type Form = {
  token: string;
  quote: QuotePage;
  onDone: (next: QuotePage) => void;
  onClose: () => void;
};

/** « Accepter et signer »: the name, the box ticked, the signature, then one button. */
export function AcceptForm({ token, quote, onDone, onClose }: Form) {
  const [name, setName] = useState("");
  const [role, setRole] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [strokes, setStrokes] = useState<Stroke[]>([]);
  const [asked, setAsked] = useState(false);
  const action = useAction();
  const missing = {
    name: name.trim().length < 2 ? "Écrivez votre nom." : null,
    agreed: agreed ? null : "Cochez cette case pour accepter.",
    signature: isSigned(strokes) ? null : "Signez dans le cadre.",
  };

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setAsked(true);
    if (missing.name || missing.agreed || missing.signature) return;
    const next = await action.run(() =>
      quotePageApi(token, "/accept", {
        name: name.trim(),
        role: role.trim() || null,
        agreed: true,
        signature: strokes,
      }),
    );
    if (next) onDone(next);
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <Field
        label="Votre nom et prénom"
        htmlFor="signer"
        error={asked ? missing.name : null}
      >
        <Input
          id="signer"
          className={TYPED}
          autoComplete="name"
          maxLength={120}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </Field>
      {!quote.individual && (
        <Field label="Votre fonction (facultatif)" htmlFor="signer-role">
          <Input
            id="signer-role"
            className={TYPED}
            autoComplete="organization-title"
            placeholder="Gérant, syndic…"
            maxLength={120}
            value={role}
            onChange={(e) => setRole(e.target.value)}
          />
        </Field>
      )}
      <div>
        <SignaturePad
          strokes={strokes}
          onChange={setStrokes}
          disabled={action.busy}
        />
        {asked && missing.signature && (
          <p className="mt-1 text-xs text-red-700" role="alert">
            {missing.signature}
          </p>
        )}
      </div>
      <div>
        <label className="flex gap-3 text-sm leading-6">
          <input
            type="checkbox"
            className="mt-0.5 size-6 shrink-0 accent-brand-navy"
            checked={agreed}
            onChange={(e) => setAgreed(e.target.checked)}
          />
          {agreement(quote)}
        </label>
        {asked && missing.agreed && (
          <p className="mt-1 text-xs text-red-700" role="alert">
            {missing.agreed}
          </p>
        )}
      </div>
      {action.error && <Alert tone="danger">{action.error}</Alert>}
      <div className="space-y-2">
        <Button type="submit" busy={action.busy} className={BIG}>
          Signer et accepter le devis
        </Button>
        <p className="text-center text-xs text-slate-600">
          Commande avec obligation de paiement, aux conditions du devis.
        </p>
        <Button
          type="button"
          variant="ghost"
          className={BIG}
          disabled={action.busy}
          onClick={onClose}
        >
          Retour au devis
        </Button>
      </div>
    </form>
  );
}

const REASONS = [
  { id: "price", label: "Le prix" },
  { id: "delay", label: "Le délai" },
  { id: "competitor", label: "J'ai choisi une autre entreprise" },
  { id: "other", label: "Une autre raison" },
] as const;

export function RefuseForm({ token, onDone, onClose }: Form) {
  const [reason, setReason] = useState<string>("other");
  const [comment, setComment] = useState("");
  const action = useAction();

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const json = { reason, comment: comment.trim() };
    const next = await action.run(() => quotePageApi(token, "/refuse", json));
    if (next) onDone(next);
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <fieldset>
        <legend className="text-sm font-medium">Pourquoi ?</legend>
        {REASONS.map((r) => (
          <label key={r.id} className="flex min-h-11 items-center gap-3">
            <input
              type="radio"
              name="reason"
              className="size-5 accent-brand-navy"
              checked={reason === r.id}
              onChange={() => setReason(r.id)}
            />
            {r.label}
          </label>
        ))}
      </fieldset>
      <Field label="Un mot à l'entreprise (facultatif)" htmlFor="refuse-why">
        <Textarea
          id="refuse-why"
          className={TYPED}
          rows={3}
          maxLength={2000}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
      </Field>
      {action.error && <Alert tone="danger">{action.error}</Alert>}
      <div className="space-y-2">
        <Button
          type="submit"
          variant="danger"
          busy={action.busy}
          className={BIG}
        >
          Refuser ce devis
        </Button>
        <Button type="button" variant="ghost" className={BIG} onClick={onClose}>
          Retour au devis
        </Button>
      </div>
    </form>
  );
}

export function QuestionForm({ token, quote, onDone, onClose }: Form) {
  const [text, setText] = useState("");
  const [replyTo, setReplyTo] = useState("");
  const action = useAction();

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const json = { text: text.trim(), reply_to: replyTo.trim() };
    const next = await action.run(() =>
      quotePageApi(token, "/questions", json),
    );
    if (next) onDone(next);
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <Field label={`Votre question à ${quote.company.name}`} htmlFor="ask">
        <Textarea
          id="ask"
          className={TYPED}
          rows={4}
          maxLength={2000}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </Field>
      <Field
        label="Votre téléphone ou e-mail"
        htmlFor="ask-reply"
        hint="Pour vous répondre."
      >
        <Input
          id="ask-reply"
          className={TYPED}
          maxLength={120}
          value={replyTo}
          onChange={(e) => setReplyTo(e.target.value)}
        />
      </Field>
      {action.error && <Alert tone="danger">{action.error}</Alert>}
      <div className="space-y-2">
        <Button
          type="submit"
          busy={action.busy}
          disabled={text.trim().length < 2}
          className={BIG}
        >
          Envoyer ma question
        </Button>
        <Button type="button" variant="ghost" className={BIG} onClick={onClose}>
          Retour au devis
        </Button>
      </div>
    </form>
  );
}
