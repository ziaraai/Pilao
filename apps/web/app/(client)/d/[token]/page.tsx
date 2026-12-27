"use client";

import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";

import {
  AcceptForm,
  QuestionForm,
  RefuseForm,
} from "@/components/quote-page/answer";
import { Alert, Button, Loading, buttonClass } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { vatLabel } from "@/lib/consultation";
import { formatCents, formatDate, formatDateTime } from "@/lib/format";
import { depositCents, quotePageApi, quotePageUrl } from "@/lib/quote-page";
import type { QuotePage } from "@/lib/types";

/** The quote as its client opens it (ADR-093): no account, the link is the key. They read it,
 * accept and sign it with a finger, refuse it, or ask a question. */
export default function QuotePageScreen() {
  return (
    <Suspense>
      <ClientQuote />
    </Suspense>
  );
}

const COPY_TRIES = 20; // the signed copy is made in a few seconds

function ClientQuote() {
  const { token } = useParams<{ token: string }>();
  const request = useSearchParams().get("retour"); // opened from a request (ADR-095)
  const [quote, setQuote] = useState<QuotePage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState<"accept" | "refuse" | "ask" | null>(null);
  const [asked, setAsked] = useState(false);
  const formAt = useRef<HTMLElement>(null);
  const tries = useRef(0);

  const load = useCallback(async () => {
    try {
      setQuote(await quotePageApi(token));
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    }
  }, [token]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the first reading
    void load();
  }, [load]);

  const waiting = quote?.state === "accepted" && !quote.signed_copy;
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => {
      tries.current += 1;
      if (tries.current > COPY_TRIES) clearInterval(timer);
      else void load();
    }, 3000);
    return () => clearInterval(timer);
  }, [waiting, load]);

  useEffect(() => {
    if (form) formAt.current?.scrollIntoView({ block: "start" });
  }, [form]);

  if (!quote)
    return error ? (
      <div className="space-y-4 py-16 text-center">
        <p className="text-lg font-semibold">{error}</p>
        <Button variant="secondary" onClick={load}>
          Réessayer
        </Button>
      </div>
    ) : (
      <Loading />
    );

  const done = (next: QuotePage) => {
    setAsked(form === "ask");
    setForm(null);
    setQuote(next);
    window.scrollTo({ top: 0 });
  };
  const open = quote.state === "open";
  const shared = {
    token,
    quote,
    onDone: done,
    onClose: () => {
      setForm(null);
      window.scrollTo({ top: 0 });
    },
  };

  return (
    <div className={`space-y-5 ${open && !form ? "pb-44 sm:pb-32" : "pb-10"}`}>
      {request && /^[\w-]{20,100}$/.test(request) && (
        <a
          href={`/demande/${request}`}
          className="inline-flex min-h-11 items-center text-sm font-semibold text-brand-navy underline"
        >
          ← Mes devis
        </a>
      )}
      <Heading quote={quote} token={token} />
      <StateNote quote={quote} token={token} />
      {asked && (
        <Alert tone="ok">
          Votre question est envoyée à {quote.company.name}.
        </Alert>
      )}
      {form ? (
        <section
          ref={formAt}
          className="scroll-mt-4 rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200"
        >
          <h2 className="mb-4 text-lg font-bold">
            {form === "accept"
              ? "Accepter et signer"
              : form === "refuse"
                ? "Refuser le devis"
                : "Poser une question"}
          </h2>
          {form === "accept" && <AcceptForm {...shared} />}
          {form === "refuse" && <RefuseForm {...shared} />}
          {form === "ask" && <QuestionForm {...shared} />}
        </section>
      ) : (
        <>
          <Document quote={quote} token={token} />
          {quote.state !== "open" && quote.state !== "accepted" && (
            <Button
              variant="secondary"
              className="min-h-12 w-full text-base"
              onClick={() => setForm("ask")}
            >
              Écrire à l&apos;entreprise
            </Button>
          )}
          <Contact quote={quote} />
        </>
      )}
      {open && !form && (
        <div className="fixed inset-x-0 bottom-0 z-10 border-t border-slate-200 bg-white/95 px-4 pb-[max(1rem,env(safe-area-inset-bottom))] pt-3 backdrop-blur">
          <div className="mx-auto max-w-2xl space-y-1">
            <Button
              className="min-h-14 w-full text-lg"
              onClick={() => setForm("accept")}
            >
              Accepter et signer
            </Button>
            <div className="grid grid-cols-2 gap-1">
              <Button
                variant="ghost"
                className="min-h-11"
                onClick={() => setForm("ask")}
              >
                Poser une question
              </Button>
              <Button
                variant="ghost"
                className="min-h-11"
                onClick={() => setForm("refuse")}
              >
                Refuser
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function Heading({ quote, token }: { quote: QuotePage; token: string }) {
  return (
    <header className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
      <div className="flex items-center gap-3">
        {quote.company.has_logo && (
          // eslint-disable-next-line @next/next/no-img-element -- from the API, without account
          <img
            src={quotePageUrl(token, "/logo")}
            alt=""
            referrerPolicy="no-referrer"
            className="h-12 max-w-32 object-contain"
          />
        )}
        <p className="font-semibold">{quote.company.name}</p>
      </div>
      <h1 className="mt-4 text-xl font-bold">
        {quote.title ?? `Devis n° ${quote.number}`}
      </h1>
      <p className="mt-1 text-sm text-slate-600">
        {[
          quote.title && `Devis n° ${quote.number}`,
          quote.issued_on && `du ${formatDate(quote.issued_on)}`,
          quote.client_name && `pour ${quote.client_name}`,
        ]
          .filter(Boolean)
          .join(" ")}
      </p>
      {quote.state !== "changed" && <Amounts quote={quote} />}
    </header>
  );
}

/** Not shown once the quote has changed: an old price is no longer offered. */
function Amounts({ quote }: { quote: QuotePage }) {
  const deposit = depositCents(quote);
  return (
    <>
      {quote.total_ttc_cents == null ? (
        <p className="mt-4 text-slate-700">
          Prix unitaires, selon les quantités commandées.
        </p>
      ) : (
        <>
          <p className="mt-4 text-3xl font-bold tabular-nums">
            {formatCents(quote.total_ttc_cents)}{" "}
            <span className="text-lg font-semibold">TTC</span>
          </p>
          <p className="text-sm text-slate-600">
            {formatCents(quote.total_ht_cents)} HT, TVA {vatLabel(quote.vat_bp)}{" "}
            : {formatCents(quote.vat_cents)}
          </p>
        </>
      )}
      <ul className="mt-3 space-y-1 text-sm text-slate-700">
        {deposit != null && (
          <li>
            Acompte à la commande : {formatCents(deposit)} TTC (
            {vatLabel(quote.deposit_bp)})
          </li>
        )}
        {quote.options_total_cents > 0 && (
          <li>
            Options non comprises : {formatCents(quote.options_total_cents)} HT
          </li>
        )}
        {quote.valid_until && quote.state === "open" && (
          <li>Valable jusqu&apos;au {formatDate(quote.valid_until)}</li>
        )}
      </ul>
    </>
  );
}

/** What is over, or done. */
function StateNote({ quote, token }: { quote: QuotePage; token: string }) {
  if (quote.state === "open") return null;
  if (quote.state === "accepted")
    return (
      <section
        role="status"
        className="rounded-xl bg-emerald-50 p-5 text-emerald-950 ring-1 ring-emerald-300"
      >
        <h2 className="text-lg font-bold">Devis accepté et signé</h2>
        <p className="mt-1 text-sm">
          Signé par {quote.signer_name} le {formatDateTime(quote.answered_at)}.{" "}
          {quote.company.name} est prévenue.
        </p>
        {quote.signed_copy ? (
          <a
            href={quotePageUrl(token, "/pdf")}
            referrerPolicy="no-referrer"
            className={buttonClass(
              "primary",
              "mt-4 min-h-12 w-full text-base sm:w-auto",
            )}
          >
            Télécharger ma copie signée
          </a>
        ) : (
          <p className="mt-3 text-sm">Votre copie signée se prépare…</p>
        )}
      </section>
    );
  const said = {
    changed:
      "Ce devis a changé ou n'est plus proposé. Demandez le nouveau à l'entreprise.",
    expired: `Ce devis n'est plus valable depuis le ${formatDate(quote.valid_until)}. Demandez-en un nouveau à l'entreprise.`,
    refused: `Vous avez refusé ce devis le ${formatDate(quote.answered_at)}. Vous changez d'avis ? Contactez l'entreprise.`,
  }[quote.state];
  return <Alert tone="warning">{said}</Alert>;
}

/** The PDF itself, page by page, as pictures: the same on every phone. */
function Document({ quote, token }: { quote: QuotePage; token: string }) {
  if (quote.state === "changed") return null;
  const version = quote.signed_copy ? "?signe" : ""; // not the picture kept from before
  return (
    <section aria-label="Le devis" className="space-y-3">
      {Array.from({ length: quote.pages }, (_, i) => (
        // eslint-disable-next-line @next/next/no-img-element -- from the API, without account
        <img
          key={`${i}${version}`}
          src={quotePageUrl(token, `/pages/${i + 1}${version}`)}
          alt={`Page ${i + 1} sur ${quote.pages} du devis`}
          loading={i ? "lazy" : "eager"}
          referrerPolicy="no-referrer"
          className="aspect-[210/297] w-full rounded-lg bg-white object-contain shadow-sm ring-1 ring-slate-200"
        />
      ))}
      <a
        href={quotePageUrl(token, "/pdf")}
        referrerPolicy="no-referrer"
        className={buttonClass("secondary", "min-h-12 w-full text-base")}
      >
        Télécharger le PDF
      </a>
    </section>
  );
}

function Contact({ quote }: { quote: QuotePage }) {
  const { name, phone, email } = quote.company;
  return (
    <section className="space-y-3 text-sm text-slate-700">
      {quote.questions.length > 0 && (
        <div className="rounded-xl bg-white p-5 ring-1 ring-slate-200">
          <h2 className="font-semibold">Vos questions</h2>
          <ul className="mt-2 space-y-2">
            {quote.questions.map((q) => (
              <li key={q.asked_at}>
                <span className="block text-xs text-slate-500">
                  {formatDateTime(q.asked_at)}
                </span>
                <span className="whitespace-pre-line">{q.text}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {(phone || email) && (
        <p className="text-center">
          {name} :{" "}
          {phone && (
            <a
              href={`tel:${phone.replace(/[^\d+]/g, "")}`}
              className="font-semibold text-brand-navy underline"
            >
              {phone}
            </a>
          )}
          {phone && email && " · "}
          {email && (
            <a
              href={`mailto:${email}`}
              className="break-words font-semibold text-brand-navy underline"
            >
              {email}
            </a>
          )}
        </p>
      )}
      <p className="text-center text-xs text-slate-500">
        Devis envoyé avec Pilao ·{" "}
        <a href="/confidentialite" className="underline">
          Confidentialité
        </a>
      </p>
    </section>
  );
}
