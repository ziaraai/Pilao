"""« Qui a gagné avant » (US-2.6, ADR-096): who won the contract before this one, for how
much and until when, from two public lists.

The buyer is recognised first (its number, its other notices, the registry), then its
contracts are read in both lists and sorted by ``app.domain.past_awards``. No model is
called: every figure is the one a public body published, with a link to it.
"""

import logging
from collections import Counter
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

from app.domain.past_awards import (
    Award,
    Subject,
    Winner,
    cpv_groups,
    merge,
    search_words,
    sort_awards,
    tidy,
)
from app.domain.public_buyer import same_body
from app.integrations.boamp import CPV_NEAR_KEY, BoampClient, BoampUnavailable
from app.integrations.boamp_awards import Buyer, read_awards, read_buyer
from app.integrations.decp import DecpClient, DecpUnavailable
from app.integrations.recherche_entreprises import (
    CompanyLookupUnavailable,
    get_company_directory,
)

logger = logging.getLogger("pilao.past_awards")
HOW_FAR = timedelta(days=8 * 365)  # two contracts of four years


class SourcesUnavailable(Exception):
    """Neither list answered: nothing can be said."""


class _Signed(Protocol):
    def contracts(
        self, siren: str, cpv_groups: Sequence[str], words: Sequence[str]
    ) -> list[Award]: ...


class _Notices(Protocol):
    def by_ids(self, ids: list[str]) -> Iterator[dict[str, Any]]: ...

    def notices_of(self, buyer: str) -> list[dict[str, Any]]: ...

    def awards(
        self, buyer: str, siret: str | None, words: Sequence[str], since: date
    ) -> list[dict[str, Any]]: ...


class _Registry(Protocol):
    def name_of(self, siret: str) -> str | None: ...

    def public_body(self, name: str, department: str | None) -> str | None: ...


@dataclass(frozen=True)
class Sources:
    decp: _Signed
    boamp: _Notices
    registry: _Registry


def real_sources() -> Sources:
    return Sources(DecpClient(), BoampClient(), get_company_directory())


@dataclass(frozen=True)
class Reading:
    buyer_siren: str | None = None
    buyer_name: str | None = None
    before: list[Award] = field(default_factory=list)
    others: list[Award] = field(default_factory=list)
    missing: tuple[str, ...] = ()  # the lists that did not answer


def read(subject: Subject, idweb: str | None, sources: Sources) -> Reading:
    """``idweb``: the notice's number when it comes from the BOAMP."""
    missing: set[str] = set()
    subject = _with_the_notice(subject, idweb, sources, missing)
    if not subject.buyer_name and not subject.buyer_siret:
        return Reading()
    siren = _siren(subject, sources, missing)
    words = search_words(subject.title, subject.buyer_name)
    groups = cpv_groups(subject.cpv_codes)
    with ThreadPoolExecutor(2) as pool:
        signed = pool.submit(sources.decp.contracts, siren, groups, words) if siren else None
        published = pool.submit(_published, subject, siren, words, sources)
        contracts: list[Award] = []
        notices: list[Award] = []
        try:
            contracts = signed.result() if signed else []
        except DecpUnavailable:
            missing.add("decp")
        try:
            notices = published.result()
        except BoampUnavailable:
            missing.add("boamp")
    if "boamp" in missing and ("decp" in missing or siren is None):
        raise SourcesUnavailable
    before, others = sort_awards(subject, merge(tidy(contracts), tidy(notices)))
    named = _named([*before, *others], sources.registry)
    return Reading(
        buyer_siren=siren,
        buyer_name=subject.buyer_name,
        before=_once(named[: len(before)]),
        others=_once(named[len(before) :]),
        missing=tuple(sorted(missing)),
    )


def _with_the_notice(
    subject: Subject, idweb: str | None, sources: Sources, missing: set[str]
) -> Subject:
    """The notice itself says who buys, and with which codes."""
    if not idweb or subject.buyer_siret:
        return subject
    try:
        record = next(iter(sources.boamp.by_ids([idweb])), None)
    except BoampUnavailable:
        missing.add("boamp")
        return subject
    if record is None:
        return subject
    buyer = read_buyer(record)
    return replace(
        subject,
        buyer_siret=buyer.siret,
        buyer_name=buyer.name or subject.buyer_name,
        department=buyer.department or subject.department,
        cpv_codes=subject.cpv_codes
        or tuple(dict.fromkeys(CPV_NEAR_KEY.findall(str(record.get("donnees") or "")))),
    )


def _siren(subject: Subject, sources: Sources, missing: set[str]) -> str | None:
    if subject.buyer_siret:
        return subject.buyer_siret[:9]
    name = subject.buyer_name or ""
    try:
        said = Counter(
            b.siret[:9]
            for r in sources.boamp.notices_of(name)
            if (b := read_buyer(r)).siret
            and _same_place(subject, b)
            and same_body(name, b.name or "")
        )
        if said and said.most_common(1)[0][1] >= 0.8 * said.total():
            return said.most_common(1)[0][0]
    except BoampUnavailable:
        missing.add("boamp")
    try:
        return sources.registry.public_body(name, subject.department)
    except CompanyLookupUnavailable:
        logger.warning("the registry did not answer: buyer not recognised")
        return None


def _same_place(subject: Subject, buyer: Buyer) -> bool:
    return not subject.department or not buyer.department or subject.department == buyer.department


def _published(
    subject: Subject, siren: str | None, words: Sequence[str], sources: Sources
) -> list[Award]:
    name = subject.buyer_name or ""
    since = (subject.published_on or datetime.now(UTC).date()) - HOW_FAR
    found = []
    for record in sources.boamp.awards(name, subject.buyer_siret, words, since):
        buyer = read_buyer(record)
        if siren and buyer.siret:
            its_own = buyer.siret[:9] == siren
        else:
            its_own = same_body(name, buyer.name or "") and _same_place(subject, buyer)
        if its_own:
            found += read_awards(record)
    return found


def _once(awards: list[Award]) -> list[Award]:
    """A contract in both lists, recognised now that every company has a name."""
    signed = [a for a in awards if a.source == "decp"]
    order = {(a.source, a.reference, a.lot, a.title): i for i, a in enumerate(awards)}
    found = merge(signed, [a for a in awards if a.source != "decp"])
    return sorted(found, key=lambda a: order[(a.source, a.reference, a.lot, a.title)])


def _named(awards: list[Award], registry: _Registry) -> list[Award]:
    """The signed contracts only give numbers: the registry gives the names."""
    names: dict[str, str | None] = {}
    for siret in dict.fromkeys(
        w.siret for a in awards for w in a.winners if w.siret and not w.name
    ):
        try:
            names[siret] = registry.name_of(siret)
        except CompanyLookupUnavailable:
            logger.warning("the registry did not answer: a company is shown by its number")
            break
    return [
        replace(
            a,
            winners=tuple(Winner(w.name or names.get(w.siret or ""), w.siret) for w in a.winners),
        )
        for a in awards
    ]
