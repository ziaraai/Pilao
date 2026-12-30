"""Indicative Go / No-Go opinion (US-3.3), from deterministic rules — no AI involved.

Each factor says what was checked and why; a factor that cannot be checked is reported as
"unknown" instead of being guessed. The verdict is only an aid: the company decides.
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from app.domain.dce import normalize as _norm
from app.domain.framework_amounts import FrameworkAmounts, describe
from app.domain.vault import KINDS as VAULT_KINDS
from app.domain.vault import PERSON

DISCLAIMER = (
    "Avis indicatif calculé à partir du DCE et de votre profil : la décision vous appartient."
)

# Loose names of documents in a RC -> compliance vault kind.
_DOC_PATTERNS: tuple[tuple[str, str], ...] = (
    ("urssaf_vigilance", r"urssaf|vigilance|\b(attestation|certificat)s? sociales?\b"),
    ("kbis", r"kbis|extrait k\b|registre du commerce"),
    ("rne_certificate", r"\brne\b|registre national des entreprises"),
    ("tax_compliance", r"fiscal|fiscaux|impots|dgfip"),
    ("insurance_decennale", r"decennale"),
    ("insurance_rc_pro", r"responsabilite civile|rc pro|assurance"),
    ("cibtp_certificate", r"cibtp|conges payes"),
    ("qualification", r"qualibat|qualipropre|qualification|certification iso|\biso\b"),
)


def compliance_kind_for(name: str, declared: str | None) -> str | None:
    """Vault kind matching a required document, from the model's hint or the document name."""
    if declared in VAULT_KINDS and declared not in ("other", PERSON):  # of a person: many papers
        return declared
    normalized = _norm(name)
    for kind, pattern in _DOC_PATTERNS:
        if re.search(pattern, normalized):
            return kind
    return None


_TAX = re.compile(r"\bfisca\w+|\bimpots?\b|\bdgfip\b")
_SOCIAL = re.compile(r"\burssaf\b|\bvigilance\b|(?<!siege )\bsocia(l|le|les|ux)\b")
_BOTH = {"tax_compliance": "Attestation fiscale", "urssaf_vigilance": "Attestation URSSAF"}


def compliance_kinds_for(name: str, declared: str | None) -> tuple[str, ...]:
    """« Attestations fiscales et sociales » is one line of the RC, and two papers."""
    kind = compliance_kind_for(name, declared)
    said = _norm(name)
    if kind in _BOTH and _TAX.search(said) and _SOCIAL.search(said):
        return tuple(_BOTH)
    return (kind,) if kind else ()


@dataclass(frozen=True)
class VaultEntry:
    kind: str
    status: str  # effective status from domain.vault
    valid_until: date | None


@dataclass(frozen=True)
class DocumentCheck:
    name: str
    phase: str
    compliance_kind: str | None
    status: str  # available | expires_before_deadline | expired | unconfirmed | mismatch | missing | to_prepare
    detail: str


_STATUS_RANK = {"valid": 0, "expiring": 1, "pending_review": 2, "mismatch": 3, "expired": 4}
# of two papers asked together, the first to look after
_WORST = ("missing", "expired", "mismatch", "expires_before_deadline", "unconfirmed", "available")


def _check_paper(kind: str, vault: list[VaultEntry], deadline: datetime | None) -> tuple[str, str]:
    """Kbis and RNE certificate are interchangeable here (open question Q2: some buyers may
    still insist on a Kbis)."""
    register = ("kbis", "rne_certificate")
    accepted = register if kind in register else (kind,)
    # Among usable documents, the one valid the longest (a renewed attestation next to
    # the old one); no end date means no expiry.
    candidates = sorted(
        (v for v in vault if v.kind in accepted),
        key=lambda v: (
            0 if v.status in ("valid", "expiring") else _STATUS_RANK.get(v.status, 9),
            -(v.valid_until or date.max).toordinal(),
        ),
    )
    if not candidates:
        return "missing", "Absent du coffre-fort."
    best = candidates[0]
    if best.status == "pending_review":
        return "unconfirmed", "Déposé mais pas encore confirmé."
    if best.status == "mismatch":
        return "mismatch", "Le SIREN du document ne correspond pas."
    if best.status not in ("valid", "expiring"):
        return "expired", "Expiré : à renouveler."
    if deadline and best.valid_until and best.valid_until < deadline.date():
        return (
            "expires_before_deadline",
            f"Expire le {best.valid_until:%d/%m/%Y}, avant la date limite de remise.",
        )
    note = " (attestation RNE : vérifiez que l'acheteur l'accepte)" if best.kind != kind else ""
    return "available", f"Disponible dans le coffre-fort{note}."


def check_documents(
    required: list[tuple[str, str, str | None]],
    vault: list[VaultEntry],
    deadline: datetime | None,
) -> list[DocumentCheck]:
    """``required`` = [(name, phase, declared kind)]."""
    checks = []
    for name, phase, declared in required:
        kinds = compliance_kinds_for(name, declared)
        if not kinds:
            checks.append(
                DocumentCheck(name, phase, None, "to_prepare", "Pièce à préparer pour ce dossier.")
            )
            continue
        papers = {kind: _check_paper(kind, vault, deadline) for kind in kinds}
        kind = min(papers, key=lambda k: _WORST.index(papers[k][0]))
        status, detail = papers[kind]
        if len(papers) > 1 and status != "available":
            detail = " ".join(
                f"{_BOTH[k]} : {said}"
                for k, (state, said) in papers.items()
                if state != "available"
            )
        checks.append(DocumentCheck(name, phase, kind, status, detail))
    return checks


@dataclass(frozen=True)
class Factor:
    label: str
    status: str  # ok | warning | blocking | unknown
    detail: str


@dataclass
class Opinion:
    score: int
    verdict: str  # go | to_study | no_go
    factors: list[Factor] = field(default_factory=list)
    disclaimer: str = DISCLAIMER


@dataclass(frozen=True)
class Inputs:
    now: datetime
    deadline: datetime | None
    estimated_amount_cents: int | None
    min_amount_cents: int | None
    max_amount_cents: int | None
    profile_keywords: list[str]  # included keywords + trade keywords
    excluded_keywords: list[str]
    tender_text: str  # title + requirements, used for the trade fit
    documents: list[DocumentCheck]
    blocking_watch_points: list[str]
    visit_mandatory: bool | None
    visit_dates: list[datetime]
    framework: FrameworkAmounts | None = None  # accord-cadre minimum / maximum
    lot_titles: list[str] = field(default_factory=list)  # the lots answered, when not all


def _framework_factor(i: Inputs, fa: FrameworkAmounts, factors: list[Factor]) -> int:
    """No estimate but an accord-cadre range: judged on the overlap with the company's range
    (the guaranteed minimum above its maximum, or the whole range under its minimum)."""
    what = f"Accord-cadre {describe(fa)}"
    low, high = fa.minimum_cents, fa.maximum_cents
    if i.min_amount_cents is not None and high is not None and high < i.min_amount_cents:
        factors.append(Factor("Montant", "warning", f"{what} : sous votre minimum."))
        return -15
    if i.max_amount_cents is not None and low is not None and low > i.max_amount_cents:
        factors.append(Factor("Montant", "warning", f"{what} : au-dessus de votre maximum."))
        return -20
    factors.append(Factor("Montant", "ok", f"{what} : dans votre fourchette."))
    return 0


def opinion(i: Inputs) -> Opinion:
    score, factors = 100, []
    text = _norm(i.tender_text)
    own = _norm(" ; ".join(i.lot_titles)) or text  # the trades of the other lots say nothing

    excluded = [k for k in i.excluded_keywords if _norm(k) and _norm(k) in own]
    # The same word can come from the profile and from a trade: list it once.
    words = [w for w in dict.fromkeys(map(_norm, i.profile_keywords)) if w]
    # a lot can be named after a place only: the market says the trade then
    matched = [w for w in words if w in own] or [w for w in words if w in text]
    if excluded:
        score -= 40
        factors.append(
            Factor("Métier", "blocking", f"Contient un mot-clé exclu : {', '.join(excluded[:3])}.")
        )
    elif not i.profile_keywords:
        factors.append(
            Factor("Métier", "unknown", "Profil sans mots-clés : adéquation non évaluée.")
        )
    elif matched:
        factors.append(
            Factor("Métier", "ok", f"Correspond à votre activité ({', '.join(matched[:3])}).")
        )
    else:
        score -= 30
        factors.append(
            Factor(
                "Métier",
                "warning",
                "Aucun de vos mots-clés n'apparaît dans l'objet ou les exigences.",
            )
        )

    amount = i.estimated_amount_cents
    if amount is None and i.framework is not None:
        score += _framework_factor(i, i.framework, factors)
    elif amount is None:
        what = "Montant du lot" if i.lot_titles else "Montant estimé"
        factors.append(Factor("Montant", "unknown", f"{what} non indiqué dans le DCE."))
    elif i.min_amount_cents is not None and amount < i.min_amount_cents:
        score -= 15
        factors.append(
            Factor(
                "Montant",
                "warning",
                f"{amount / 100:,.0f} € HT : sous votre minimum.".replace(",", " "),
            )
        )
    elif i.max_amount_cents is not None and amount > i.max_amount_cents:
        score -= 20
        factors.append(
            Factor(
                "Montant",
                "warning",
                f"{amount / 100:,.0f} € HT : au-dessus de votre maximum.".replace(",", " "),
            )
        )
    else:
        factors.append(
            Factor(
                "Montant",
                "ok",
                f"{amount / 100:,.0f} € HT : dans votre fourchette.".replace(",", " "),
            )
        )

    if i.deadline is None:
        factors.append(
            Factor(
                "Délai", "unknown", "Date limite de remise non trouvée : vérifiez-la dans le RC."
            )
        )
    else:
        days = (i.deadline - i.now).total_seconds() / 86400
        if days < 0:
            score = 0
            factors.append(Factor("Délai", "blocking", "La date limite de remise est dépassée."))
        elif days < 3:
            score -= 40
            factors.append(
                Factor("Délai", "blocking", f"Moins de 3 jours pour répondre ({days:.0f} j).")
            )
        elif days < 10:
            score -= 15
            factors.append(
                Factor("Délai", "warning", f"{days:.0f} jours pour répondre : délai serré.")
            )
        else:
            factors.append(Factor("Délai", "ok", f"{days:.0f} jours pour répondre."))

    if i.visit_mandatory and i.visit_dates and all(d < i.now for d in i.visit_dates):
        score -= 40
        factors.append(Factor("Visite", "blocking", "La visite obligatoire est déjà passée."))
    elif i.visit_mandatory:
        factors.append(Factor("Visite", "warning", "Visite obligatoire : à planifier."))

    problems = [
        d
        for d in i.documents
        if d.status in ("missing", "expired", "expires_before_deadline", "mismatch")
    ]
    if problems:
        score -= min(30, 10 * len(problems))
        factors.append(
            Factor(
                "Pièces",
                "warning",
                f"{len(problems)} pièce(s) à obtenir ou renouveler : "
                + ", ".join(d.name for d in problems[:4])
                + ".",
            )
        )
    elif i.documents:
        factors.append(Factor("Pièces", "ok", "Pièces administratives disponibles ou à préparer."))

    if i.blocking_watch_points:
        score -= min(30, 15 * len(i.blocking_watch_points))
        factors.append(
            Factor("Points de vigilance", "blocking", "; ".join(i.blocking_watch_points[:2]))
        )

    score = max(0, min(100, score))
    verdict = "go" if score >= 70 else "to_study" if score >= 40 else "no_go"
    if any(f.status == "blocking" for f in factors) and verdict == "go":
        verdict = "to_study"
    return Opinion(score, verdict, factors)
