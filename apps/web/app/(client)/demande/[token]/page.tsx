"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { Draft } from "@/components/requests/draft";
import { Offers } from "@/components/requests/offers";
import { BIG, Panel } from "@/components/requests/panel";
import { PriorityPicker } from "@/components/requests/priorities";
import { Alert, Button, Loading, Spinner, buttonClass } from "@/components/ui";
import { ApiError, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import { linkApi } from "@/lib/link-api";
import {
  placeText,
  progressText,
  requestApi,
  serviceText,
} from "@/lib/requests";
import type { ClientRequest, RequestPriority } from "@/lib/types";

/** A client's own page (ADR-095): the request read again and sent, then its quotes. No account:
 * the address is the key. */
export default function RequestScreen() {
  return (
    <Suspense fallback={<Loading />}>
      <Request />
    </Suspense>
  );
}

const READING_MS = 2_000;
const WAITING_MS = 60_000;

function Request() {
  const { token } = useParams<{ token: string }>();
  const [request, setRequest] = useState<ClientRequest | null>(null);
  const [error, setError] = useState<{ message: string; gone: boolean } | null>(
    null,
  );
  const [erased, setErased] = useState(false);

  const load = useCallback(async () => {
    try {
      setRequest(await requestApi(token));
      setError(null);
    } catch (err) {
      setError({
        message: errorMessage(err),
        gone: err instanceof ApiError && err.status === 404,
      });
    }
  }, [token]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the first reading
    void load();
  }, [load]);

  // read again while Pilao reads the text, then while the quotes come, and back on this tab
  const status = request?.status;
  const every =
    status === "reading" ? READING_MS : status === "open" ? WAITING_MS : 0;
  useEffect(() => {
    if (!every) return;
    const read = () => !document.hidden && void load();
    const timer = setInterval(read, every);
    document.addEventListener("visibilitychange", read);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", read);
    };
  }, [every, load]);
  useEffect(() => {
    // « ← » from a quote: the browser may show the page as it was
    const back = (e: PageTransitionEvent) => e.persisted && void load();
    window.addEventListener("pageshow", back);
    return () => window.removeEventListener("pageshow", back);
  }, [load]);

  if (erased)
    return (
      <Panel title="Votre demande est effacée">
        <p className="text-slate-700">
          Votre texte, vos fichiers et vos coordonnées sont effacés de Pilao.
        </p>
        <NewOne />
      </Panel>
    );
  if (!request)
    return error ? (
      <div className="space-y-4 py-12 text-center">
        <p className="text-lg font-semibold">{error.message}</p>
        {error.gone ? (
          <NewOne />
        ) : (
          <Button variant="secondary" onClick={load}>
            Réessayer
          </Button>
        )}
      </div>
    ) : (
      <Loading />
    );
  if (request.status === "reading")
    return (
      <Panel>
        <p
          className="flex items-center gap-3 py-6 text-lg font-semibold"
          role="status"
        >
          <Spinner /> Pilao lit votre demande…
        </p>
        <p className="text-sm text-slate-600">
          Quelques secondes. Vous la relirez avant qu&apos;elle parte.
        </p>
      </Panel>
    );
  if (request.status === "draft")
    return <Draft token={token} request={request} onDone={setRequest} />;
  return (
    <Sent
      token={token}
      request={request}
      onChange={setRequest}
      onErased={() => setErased(true)}
    />
  );
}

function NewOne() {
  return (
    <Link
      href="/demande"
      className={buttonClass("secondary", "mt-4 min-h-12 text-base")}
    >
      Écrire une nouvelle demande
    </Link>
  );
}

/** Sent: what comes back, in the order that matters. */
function Sent({
  token,
  request,
  onChange,
  onErased,
}: {
  token: string;
  request: ClientRequest;
  onChange: (next: ClientRequest) => void;
  onErased: () => void;
}) {
  const action = useAction();
  const open = request.status === "open";
  const chosen = request.offers.find((o) => o.state === "accepted");

  async function change(priorities: RequestPriority[]) {
    onChange({ ...request, priorities }); // the choice shows at once, the order follows
    const next = await action.run(() =>
      requestApi(token, "/priorities", { method: "PUT", json: { priorities } }),
    );
    onChange(next ?? request);
  }

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold text-balance">
          {request.need?.title ?? "Votre demande"}
        </h1>
        <p className="mt-1 text-slate-600">
          {request.need && placeText(request.need)}
        </p>
      </div>
      {request.status === "chosen" && (
        <Alert tone="ok">
          <strong>
            Vous avez accepté le devis de {chosen?.company ?? "l'entreprise"}.
          </strong>{" "}
          Elle a vos coordonnées et vous contacte. Les autres entreprises sont
          prévenues.
        </Alert>
      )}
      {request.status === "closed" && (
        <Alert tone="info">
          {request.end_reason === "client"
            ? "Vous avez arrêté cette demande."
            : request.end_reason === "expired"
              ? "Trente jours ont passé : cette demande ne reçoit plus de devis."
              : "Cette demande a été arrêtée par Pilao."}{" "}
          <Link href="/demande" className="font-semibold underline">
            Écrire une nouvelle demande
          </Link>
        </Alert>
      )}
      {open && (
        <Panel>
          <p role="status" className="font-semibold">
            {progressText(request)}
          </p>
          <p className="mt-1 text-sm text-slate-600">
            Pilao vous prévient par e-mail à chaque devis. Votre demande reste
            ouverte jusqu&apos;au {formatDate(request.closes_on)}.
          </p>
        </Panel>
      )}
      {open && request.offers.length > 0 && (
        <Panel
          title="Qu'est-ce qui compte le plus pour vous ?"
          hint="Changez vos choix : le classement se refait aussitôt."
        >
          <PriorityPicker value={request.priorities} onChange={change} />
        </Panel>
      )}
      {action.error && <Alert tone="danger">{action.error}</Alert>}
      {request.offers.length > 0 && <Offers request={request} token={token} />}
      {open && request.offers.length > 1 && (
        <p className="text-sm text-slate-600">
          Le classement est calculé sur des chiffres : le prix, les travaux déjà
          faits, la date, la distance et les attestations. Aucune entreprise ne
          paie pour monter.
        </p>
      )}
      <Summary request={request} />
      <Manage
        token={token}
        open={open}
        onStopped={onChange}
        onErased={onErased}
      />
    </div>
  );
}

function Summary({ request }: { request: ClientRequest }) {
  return (
    <details className="rounded-xl bg-white px-5 py-3 text-sm ring-1 ring-slate-200">
      <summary className="min-h-8 cursor-pointer font-semibold">
        Votre demande
      </summary>
      {request.need && (
        <ul className="mt-2 list-disc space-y-1 pl-5">
          {request.need.services.map((s, i) => (
            <li key={i}>{serviceText(s)}</li>
          ))}
        </ul>
      )}
      <p className="mt-3 whitespace-pre-line text-slate-700">{request.text}</p>
      {request.files.length > 0 && (
        <p className="mt-2 text-slate-600">
          {request.files.map((f) => f.name).join(", ")}
        </p>
      )}
    </details>
  );
}

/** « Arrêter » or « Effacer »: asked twice, on the spot. */
function Manage({
  token,
  open,
  onStopped,
  onErased,
}: {
  token: string;
  open: boolean;
  onStopped: (next: ClientRequest) => void;
  onErased: () => void;
}) {
  const [asking, setAsking] = useState<"stop" | "erase" | null>(null);
  const action = useAction();

  async function confirm() {
    if (asking === "stop") {
      const next = await action.run(() =>
        requestApi(token, "/stop", { method: "POST" }),
      );
      if (next) {
        setAsking(null);
        onStopped(next);
      }
      return;
    }
    const done = await action.run(async () => {
      await linkApi(`/client-requests/${encodeURIComponent(token)}`, {
        method: "DELETE",
      });
      return true;
    });
    if (done) onErased();
  }

  if (asking)
    return (
      <Panel
        title={
          asking === "stop"
            ? "Arrêter votre demande ?"
            : "Effacer votre demande ?"
        }
        hint={
          asking === "stop"
            ? "Vous ne recevrez plus de devis et ceux reçus ne pourront plus être acceptés. Les entreprises sont prévenues."
            : "Votre texte, vos fichiers et vos coordonnées sont effacés tout de suite, et cette page n'existera plus. Une entreprise dont vous avez accepté le devis garde ce devis."
        }
      >
        {action.error && (
          <div className="mb-3">
            <Alert tone="danger">{action.error}</Alert>
          </div>
        )}
        <Button
          variant="danger"
          className={BIG}
          busy={action.busy}
          onClick={confirm}
        >
          {asking === "stop" ? "Oui, arrêter" : "Oui, tout effacer"}
        </Button>
        <Button
          variant="ghost"
          className="mt-1 min-h-11 w-full"
          onClick={() => setAsking(null)}
        >
          Retour
        </Button>
      </Panel>
    );
  return (
    <div className="flex flex-wrap justify-center gap-1">
      {open && (
        <Button
          variant="ghost"
          className="min-h-11"
          onClick={() => setAsking("stop")}
        >
          Arrêter ma demande
        </Button>
      )}
      <Button
        variant="ghost"
        className="min-h-11"
        onClick={() => setAsking("erase")}
      >
        Effacer ma demande
      </Button>
    </div>
  );
}
