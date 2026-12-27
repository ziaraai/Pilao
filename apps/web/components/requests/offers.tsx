import { Badge, buttonClass } from "@/components/ui";
import { formatDate } from "@/lib/format";
import { offerPrice, sortedScores } from "@/lib/requests";
import type {
  ClientRequest,
  ReceivedOffer,
  RequestPriority,
} from "@/lib/types";

const STATE: Partial<
  Record<ReceivedOffer["state"], { label: string; tone: "ok" | "neutral" }>
> = {
  accepted: { label: "Accepté", tone: "ok" },
  refused: { label: "Refusé", tone: "neutral" },
  over: { label: "Terminé", tone: "neutral" },
};

/** The quotes in the order that matters to this client, each with the reason of its place. */
export function Offers({
  request,
  token,
}: {
  request: ClientRequest;
  token: string;
}) {
  const live = request.offers.filter((o) => o.state !== "refused");
  return (
    <ol className="space-y-4">
      {request.offers.map((offer) => (
        <Offer
          key={offer.id}
          offer={offer}
          request={request}
          rank={
            request.status === "open" && offer.state !== "refused"
              ? live.indexOf(offer) + 1
              : null
          }
          token={token}
        />
      ))}
    </ol>
  );
}

function Offer({
  offer,
  request,
  rank,
  token,
}: {
  offer: ReceivedOffer;
  request: ClientRequest;
  rank: number | null;
  token: string;
}) {
  const price = offerPrice(offer, request.kind);
  const state = STATE[offer.state];
  const first = rank === 1 && request.offers.length > 1;
  const dim = offer.state === "refused" || offer.state === "over";
  const comparing = request.status === "open" && !dim; // once chosen, nothing to compare
  return (
    <li
      className={`rounded-xl bg-white p-5 shadow-sm ${first || offer.state === "accepted" ? "ring-2 ring-brand-green" : "ring-1 ring-slate-200"} ${dim ? "opacity-75" : ""}`}
    >
      <div className="flex flex-col justify-between gap-x-4 gap-y-3 sm:flex-row sm:items-start">
        <div className="flex min-w-0 items-start gap-3">
          {rank && (
            <span
              className={`flex size-9 shrink-0 items-center justify-center rounded-full text-base font-bold ${first ? "bg-brand-green text-brand-navy" : "bg-slate-100 text-slate-700"}`}
              aria-label={`Rang ${rank}`}
            >
              {rank}
            </span>
          )}
          <div className="min-w-0">
            <h3 className="text-lg font-bold">{offer.company}</h3>
            <p className="mt-0.5 flex flex-wrap gap-1.5">
              {state && <Badge tone={state.tone}>{state.label}</Badge>}
              {offer.is_new && !dim && (
                <Badge tone="info">Nouvelle sur Pilao</Badge>
              )}
            </p>
          </div>
        </div>
        <p className="sm:text-right">
          <span className="block text-xl font-bold tabular-nums">
            {price.main}
          </span>
          <span className="block text-xs text-slate-600">{price.unit}</span>
          <span className="block text-xs text-slate-600">{price.detail}</span>
        </p>
      </div>
      {comparing && offer.reason && (
        <p className="mt-3 text-[15px]">
          {first && <strong>En premier pour vous : </strong>}
          {first
            ? offer.reason.charAt(0).toLowerCase() + offer.reason.slice(1)
            : offer.reason}
          .
        </p>
      )}
      {offer.message && (
        <blockquote className="mt-3 whitespace-pre-line border-l-4 border-slate-200 pl-3 text-sm text-slate-700">
          {offer.message}
        </blockquote>
      )}
      {comparing && offer.scores.length > 0 && (
        <Bars offer={offer} chosen={request.priorities} />
      )}
      {offer.starts_on && !dim && (
        <p className="mt-3 text-sm text-slate-600">
          Peut commencer le {formatDate(offer.starts_on)}.
        </p>
      )}
      {offer.url && (
        <a
          href={`${offer.url}?retour=${encodeURIComponent(token)}`}
          className={buttonClass(
            first || offer.state === "accepted" ? "primary" : "secondary",
            "mt-4 min-h-12 w-full text-base",
          )}
        >
          {offer.state === "accepted"
            ? "Voir le devis signé"
            : "Voir le devis, l'accepter ou poser une question"}
        </a>
      )}
      {offer.state === "updating" && (
        <p className="mt-4 text-sm text-slate-600">
          L&apos;entreprise change son devis : revenez dans un moment.
        </p>
      )}
    </li>
  );
}

/** How the quote stands on each criterion, the client's choices first. */
function Bars({
  offer,
  chosen,
}: {
  offer: ReceivedOffer;
  chosen: RequestPriority[];
}) {
  return (
    <ul className="mt-4 grid gap-x-6 gap-y-2 sm:grid-cols-2">
      {sortedScores(offer, chosen).map((s) => {
        const on = chosen.length === 0 || chosen.includes(s.key);
        return (
          <li
            key={s.key}
            className={`text-xs ${on ? "font-semibold text-slate-900" : "text-slate-600"}`}
          >
            <span className="flex justify-between gap-2">
              <span>{s.label}</span>
              <span className="tabular-nums">{s.score} sur 100</span>
            </span>
            <span
              className="mt-1 block h-2 overflow-hidden rounded-full bg-slate-200"
              aria-hidden="true"
            >
              <span
                className={`block h-full rounded-full ${on ? "bg-brand-navy" : "bg-slate-400"}`}
                style={{ width: `${s.score}%` }}
              />
            </span>
          </li>
        );
      })}
    </ul>
  );
}
