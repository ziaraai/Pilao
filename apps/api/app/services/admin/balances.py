"""What is left on the accounts that Pilao pays with (OpenRouter, ElevenLabs), asked to each one
when the operator looks. Nothing is kept; the keys never leave the server."""

from app.ai import realtime
from app.ai.openrouter import KeyRefused, OpenRouter, OpenRouterUnavailable
from app.core import runtime
from app.platform_settings import LIVE_KEY
from app.schemas.admin import BalanceOut

NOT_ALLOWED = (
    "Votre clé ElevenLabs n'a pas le droit de lire le solde. Chez ElevenLabs, « Developers », "
    "« API Keys », donnez à cette clé l'accès « User » en lecture."
)
_SIGNS = {"usd": "$", "eur": "€", "gbp": "£"}


def openrouter(client: OpenRouter) -> BalanceOut:
    key = runtime.api_key()
    if not key:
        return BalanceOut(unit="usd", has_key=False)
    try:
        credit = client.credit(key)
    except KeyRefused:
        return BalanceOut(unit="usd", has_key=True, problem="OpenRouter refuse la clé.")
    except OpenRouterUnavailable:
        return BalanceOut(unit="usd", has_key=True, problem="OpenRouter ne répond pas.")
    left = round(credit.total_usd - credit.used_usd, 2)
    return BalanceOut(unit="usd", has_key=True, left=left, total=credit.total_usd)


def elevenlabs() -> BalanceOut:
    if not runtime.secret(LIVE_KEY):
        return BalanceOut(unit="credits", has_key=False)
    try:
        found = realtime.balance()
    except realtime.RealtimeError as exc:
        refused = isinstance(exc, realtime.KeyRefused) and "permission" in str(exc).lower()
        problem = NOT_ALLOWED if refused else str(exc)
        return BalanceOut(unit="credits", has_key=True, problem=problem)
    notes = []
    if found.over > 0:
        sign = _SIGNS.get(found.currency, found.currency.upper())
        spent = f"{found.over:.2f}".replace(".", ",")
        notes.append(f"Dépassement en cours : {spent} {sign}, en plus du forfait.")
    if found.unpaid:
        notes.append("Une facture ElevenLabs attend son paiement.")
    return BalanceOut(
        unit="credits",
        has_key=True,
        left=found.left,
        total=found.total,
        renews_at=found.renews_at,
        notes=notes,
    )
