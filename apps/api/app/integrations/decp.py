"""The contracts public buyers signed: « Données essentielles de la commande publique », on
the open data site of the ministry (Explore API v2.1, the same as BOAMP; checked on real
replies on 27/12, docs/07 §4).

Two lists: the current one (contracts published since 2024, with the number of offers) and
the one of before (since 2018). A line is a contract, or a lot. The company that won is a
SIRET: its name comes from the registry. An empty field says « NC », « CDL » or « MQ NC ».
"""

import logging
import re
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import get_settings
from app.domain.past_awards import Award, Winner, clean_title

logger = logging.getLogger("pilao.decp")
DATASETS = ("decp-2022-marches-valides", "decp-v3-marches-valides")
PAGE_SIZE = 100  # the most /records gives: the newest contracts of the buyer
MAX_ATTEMPTS = 3
MIN_AMOUNT_EUR = 500  # below: a unit price, not the amount of a contract
MAX_MONTHS = 240


class DecpUnavailable(Exception):
    """The ministry's list did not answer usably."""


class DecpClient:
    def __init__(
        self,
        base_url: str | None = None,
        http: httpx.Client | None = None,
        sleep: Any = time.sleep,
    ) -> None:
        self._base = (base_url or get_settings().decp_api_url).rstrip("/")
        self._http = http or httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0))
        self._sleep = sleep

    def contracts(self, siren: str, cpv_groups: Sequence[str], words: Sequence[str]) -> list[Award]:
        """What a buyer signed in these families of codes, or with these words, newest first."""
        if not re.fullmatch(r"\d{9}", siren):
            raise ValueError("siren must be 9 digits")
        about = [f'startswith(codecpv,"{g}")' for g in cpv_groups if re.fullmatch(r"\d{2,8}", g)]
        about += [f'search(objet,"{w}")' for w in words if re.fullmatch(r"[a-z]+", w)]
        where = f'startswith(acheteur_id,"{siren}")'
        if about:
            where += f" and ({' or '.join(about)})"
        params = {"where": where, "order_by": "datenotification desc", "limit": PAGE_SIZE}
        with ThreadPoolExecutor(len(DATASETS)) as pool:
            pages = list(pool.map(lambda d: (d, self._records(d, params)), DATASETS))
        return [a for name, rows in pages for r in rows if (a := to_award(r, name))]

    def _records(self, dataset: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        last = "no reply"
        for attempt in range(MAX_ATTEMPTS):
            try:
                res = self._http.get(
                    f"{self._base}/catalog/datasets/{dataset}/records", params=params
                )
                if res.status_code < 400:
                    rows = res.json().get("results")
                    if isinstance(rows, list):
                        return [r for r in rows if isinstance(r, dict)]
                    last = "reply without results"
                else:
                    last = f"HTTP {res.status_code}"
                    if res.status_code != 429 and res.status_code < 500:
                        break
            except (httpx.HTTPError, ValueError, AttributeError) as exc:
                last = str(exc)
            logger.warning("DECP %s: %s, attempt %d", dataset, last, attempt + 1)
            if attempt < MAX_ATTEMPTS - 1:
                self._sleep(2**attempt)
        raise DecpUnavailable(last)


def _number(value: Any) -> float | None:
    try:
        return float(str(value).replace(",", ".").strip())
    except ValueError:
        return None


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _siret(value: Any) -> str | None:
    digits = str(value).strip() if value is not None else ""
    if not re.fullmatch(r"\d{11,14}", digits):
        return None
    return digits.zfill(14)  # some files lost the zeros in front


def to_award(row: dict[str, Any], dataset: str) -> Award | None:
    title = clean_title(str(row.get("objet") or ""))
    signed = _day(row.get("datenotification"))
    if not title or signed is None:
        return None
    amount = _number(row.get("montantmodification")) or _number(row.get("montant"))
    months = _number(row.get("dureemoismodification")) or _number(row.get("dureemois"))
    offers = _number(row.get("offresrecues"))
    kind = f"{row.get('nature')} {row.get('techniques')}".lower()
    winners = [_siret(row.get(f"titulaire_id_{i}")) for i in (1, 2, 3)]
    reference = str(row.get("id") or "")
    buyer = str(row.get("acheteur_id") or "")
    query = quote(f'acheteur_id:"{buyer}" AND id:"{reference}"', safe="")
    return Award(
        source="decp",
        reference=reference,
        title=title,
        signed_on=signed,
        months=int(months) if months and 1 <= months <= MAX_MONTHS else None,
        amount_cents=round(amount * 100) if amount and amount >= MIN_AMOUNT_EUR else None,
        ceiling="accord-cadre" in kind,
        offers=int(offers) if offers and offers >= 1 else None,
        winners=tuple(Winner(None, s) for s in dict.fromkeys(winners) if s),
        cpv=(str(row.get("codecpv") or "").split("-")[0].strip() or None),
        url=f"https://data.economie.gouv.fr/explore/dataset/{dataset}/table/?q={query}",
    )
