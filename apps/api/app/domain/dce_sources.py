"""Where a notice's DCE lives, read from its link (spec « Récupération des DCE », § 3 and § 7.1).

Pure functions: no network. PLACE and the regional Atexo platforms are recognised by the shape
of their consultation links, so any Atexo site works, named or not; the robot only runs on an
Atexo link that carries both the consultation number and the buyer's code.
"""

import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import parse_qs, quote, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from app.domain.pricing import fold

Platform = Literal["atexo", "aws", "achatpublic", "e_marchespublics", "marches_securises", "other"]

PARIS = ZoneInfo("Europe/Paris")
ATEXO_SITES: dict[str, str] = {
    "www.marches-publics.gouv.fr": "PLACE",
    "marches-publics.gouv.fr": "PLACE",
    "marches.maximilien.fr": "Maximilien",
    "marches.megalis.bretagne.bzh": "Mégalis Bretagne",
    "marches.ternum-bfc.fr": "Territoires numériques BFC",
    "demat-ampa.fr": "AMPA",
    "plateforme.alsacemarchespublics.eu": "Alsace Marchés Publics",
    "www.mpe76.fr": "MPE 76",
    # each one opened and a DCE retrieved on 2026-12-22 (docs/07 § 8)
    "marchespublics596280.fr": "Marchés publics 59-62-80",
    "marchespublics.nantesmetropole.fr": "Nantes Métropole",
    "mpe.mairie-marseille.fr": "Ville de Marseille",
    "marchespublics.ampmetropole.fr": "Aix-Marseille-Provence Métropole",
    "marches.departement13.fr": "Département des Bouches-du-Rhône",
    "webmarche.solaere.recia.fr": "Solaere (Recia)",
    "marches.local-trust.com": "Local Trust",
    "marches-publics.departement974.fr": "Département de La Réunion",
    "webmarche.adullact.org": "Adullact",
    "marchespublics.paysdelaloire.fr": "Pays de la Loire",
    "www.eguadeloupe.com": "eGuadeloupe",
    "marchespublics.ain.fr": "Marchés publics de l'Ain",
    "marchespublics.eure.fr": "Marchés publics de l'Eure",
    "marches-publics.inrap.fr": "Inrap",
}
# hostname suffix -> platform (captcha or no robots: guided retrieval only)
_OTHER_PLATFORMS: tuple[tuple[str, Platform], ...] = (
    ("marches-publics.info", "aws"),
    ("aws-achat.info", "aws"),
    ("achatpublic.com", "achatpublic"),
    ("e-marchespublics.com", "e_marchespublics"),
    ("marches-securises.fr", "marches_securises"),
)
_CONSULTATION_PATH = re.compile(
    r"^(?:/(?:app|index)\.php)?/entreprise/consultation/([0-9]+)/?$", re.IGNORECASE
)
_DETAIL_PAGES = {
    "entreprise.entreprisedetailconsultation",
    "entreprise.entreprisedetailsconsultation",
    "entreprise.entreprisedemandetelechargementdce",
}
_DEFAULT_PORTS = {"http": 80, "https": 443}
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_SIZE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(Ko|Mo|Go)\b", re.IGNORECASE)
_FACTORS = {"ko": 1024, "mo": 1024**2, "go": 1024**3}
# « PPP1ZD-87/6199/2026-10-CC »: a BOAMP form writes its own number before the buyer's reference
_BOAMP_PREFIX = re.compile(r"^PPP[0-9A-Z]+-\d+/\d+/")
_COMMON_WORDS = re.compile(
    r"accord|avec|bons|cadre|commandes?|dans|fournitures?|marches?|pour|prestations?|publics?"
    r"|services?|travaux"
)
_DEADLINE = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s+(\d{1,2})[:h](\d{2})")


@dataclass(frozen=True)
class DceSource:
    url: str  # the cleaned link
    platform: Platform
    site: str  # « PLACE », « Maximilien »… else the domain, without its port
    host: str  # domain with its port, to build addresses
    scheme: str
    consultation_id: str | None
    org_acronym: str | None

    @property
    def automatic(self) -> bool:
        return self.platform == "atexo" and bool(self.consultation_id and self.org_acronym)

    @property
    def searchable(self) -> bool:
        """An Atexo platform without the consultation: its public search may find it."""
        return self.platform == "atexo" and not self.automatic

    @property
    def known(self) -> bool:
        """One of the Atexo platforms Pilao knows: the only hosts its robot visits."""
        return self.platform == "atexo" and self.host in ATEXO_SITES

    @property
    def home_only(self) -> bool:
        if self.platform == "atexo":
            return self.consultation_id is None
        parts = urlsplit(self.url)
        return parts.path in ("", "/") and not parts.query


@dataclass(frozen=True)
class PageFacts:
    """What the public page of an Atexo consultation shows."""

    size_label: str | None  # « 10,56 Mo »
    deadline_at: datetime | None
    closed: bool


@dataclass(frozen=True)
class Change:
    size_changed: bool
    deadline_changed: bool
    new_deadline: datetime | None


def _platform(hostname: str) -> Platform | None:
    for suffix, platform in _OTHER_PLATFORMS:
        if hostname == suffix or hostname.endswith("." + suffix):
            return platform
    return None


def _first(query: dict[str, list[str]], *keys: str) -> str | None:
    for key in keys:
        if query.get(key):
            return query[key][0] or None
    return None


def _atexo_ids(path: str, query: dict[str, list[str]]) -> tuple[bool, str | None, str | None]:
    """(is an Atexo link, consultation number, buyer's code). ``query`` keys are lower case."""
    code = _first(query, "orgacronyme")
    match = _CONSULTATION_PATH.match(path)
    if match:
        return True, match.group(1), code
    page = (_first(query, "page") or "").lower()
    if page in _DETAIL_PAGES or (
        page == "entreprise.entrepriseadvancedsearch" and "allcons" in query
    ):
        number = _first(query, "id", "refconsultation")
        return True, number if number and re.fullmatch(r"[0-9]+", number) else None, code
    if page.startswith("entreprise."):
        return True, None, code
    return False, None, None


def recognize(url: str | None) -> DceSource | None:
    """The source behind a link, or ``None`` when it is not an http(s) link (control
    characters refused). A known Atexo platform is always reached in HTTPS."""
    if not url or not url.strip():
        return None
    text = html.unescape(url.strip())
    if _CONTROL.search(text):
        return None
    try:
        parts = urlsplit(text)
        hostname = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not hostname:
        return None
    if hostname in ATEXO_SITES:
        scheme = "https"  # a notice's http:// link to PLACE: same consultation
    if port == _DEFAULT_PORTS.get(scheme) or (hostname in ATEXO_SITES):
        port = None
    host = f"{hostname}:{port}" if port else hostname
    clean = urlunsplit((scheme, host, parts.path, parts.query, ""))
    raw = parse_qs(parts.query, keep_blank_values=True)
    query = {key.lower(): values for key, values in raw.items()}
    is_atexo, number, code = _atexo_ids(parts.path, query)
    if is_atexo or hostname in ATEXO_SITES:
        return DceSource(
            clean, "atexo", ATEXO_SITES.get(hostname, hostname), host, scheme, number, code
        )
    return DceSource(clean, _platform(hostname) or "other", hostname, host, scheme, None, None)


_GUIDED_NAMES: dict[str, str] = {
    "aws": "AWS (marches-publics.info)",
    "achatpublic": "achatpublic.com",
    "e_marchespublics": "e-marchespublics.com",
    "marches_securises": "Marchés Sécurisés",
}
NO_LINK = "Sans lien vers le DCE"


def platform_group(src: DceSource | None) -> tuple[str, Literal["robot", "guided", "none"]]:
    """The line of « Plateformes des DCE » (admin) a link counts in, and how its DCE is
    retrieved: by the robot (a known Atexo platform), guided, or no link at all."""
    if src is None:
        return NO_LINK, "none"
    if src.platform == "atexo":
        return src.site, "robot" if src.known else "guided"
    name = _GUIDED_NAMES.get(src.platform)
    return (name or src.host.split(":")[0]), "guided"


def consultation_url(src: DceSource) -> str:
    return (
        f"{src.scheme}://{src.host}/entreprise/consultation/{src.consultation_id}"
        f"?orgAcronyme={quote(src.org_acronym or '', safe='')}"
    )


def download_url(src: DceSource) -> str:
    return (
        f"{src.scheme}://{src.host}/index.php?page=Entreprise.EntrepriseDemandeTelechargementDce"
        f"&id={src.consultation_id}&orgAcronyme={quote(src.org_acronym or '', safe='')}"
    )


def search_word(reference: str | None) -> str | None:
    """The buyer's reference as its platform knows it, ``None`` when it says nothing."""
    word = _BOAMP_PREFIX.sub("", " ".join((reference or "").split()))
    word = re.sub(r"\s*([-_/])\s*", r"\1", word)
    return word if len(word) >= 3 else None


def search_url(src: DceSource, reference: str | None) -> str | None:
    """The platform's public search on this reference (Atexo only)."""
    word = search_word(reference)
    if word is None or not src.searchable:
        return None
    return (
        f"{src.scheme}://{src.host}/?page=Entreprise.EntrepriseAdvancedSearch&searchAnnCons"
        f"&keyWord={quote(word, safe='')}"
    )


def same_reference(notice: str, found: str) -> bool:
    """« 2026/035 » and « 2026-035 » are the same one; « 2026-10 » and « 2026-10-CC » are not."""
    a, b = (re.sub(r"[^a-z0-9]", "", fold(r)) for r in (search_word(notice) or "", found))
    return bool(a) and a == b


def _subject_words(title: str) -> set[str]:
    words = re.findall(r"[a-z0-9]{4,}", fold(title.lower().replace("œ", "oe")))
    return {word for word in words if not _COMMON_WORDS.fullmatch(word)}


def same_subject(notice: str, found: str) -> bool:
    """Two titles of the same contract share at least half of the shorter one's words, and two
    words when it has them: two buyers may give the same reference (« 202607 »)."""
    if fold(notice) == fold(found):
        return True
    a, b = _subject_words(notice), _subject_words(found)
    shorter, common = min(len(a), len(b)), len(a & b)
    return shorter > 0 and common >= min(2, shorter) and 2 * common >= shorter


def terms_url(src: DceSource) -> str | None:
    """The platform's terms of use, which Pilao accepts on the company's behalf (Atexo only)."""
    if src.platform != "atexo":
        return None
    return f"{src.scheme}://{src.host}/entreprise/footer/conditions-utilisation"


def parse_size(label: str | None) -> int | None:
    match = _SIZE.search(label or "")
    if match is None:
        return None
    return round(float(match.group(1).replace(",", ".")) * _FACTORS[match.group(2).lower()])


def format_size(n: int) -> str:
    mo = n / 1024**2
    if mo >= 1024:
        value, unit = mo / 1024, "Go"
    else:
        value, unit = mo, "Mo"
    text = f"{value:.0f}" if abs(value - round(value)) < 0.05 else f"{value:.1f}"
    return f"{text.replace('.', ',')} {unit}"


def parse_deadline(text: str | None) -> datetime | None:
    """« 30/11/2026 12:00 » (Paris time) as UTC."""
    match = _DEADLINE.search(text or "")
    if match is None:
        return None
    day, month, year, hour, minute = (int(g) for g in match.groups())
    try:
        local = datetime(year, month, day, hour, minute, tzinfo=PARIS)
    except ValueError:
        return None
    return local.astimezone(UTC)


_DROP = "3. Glissez le ZIP ou les fichiers ci-dessous."


def guide(platform: Platform, reference: str | None, home_only: bool = False) -> tuple[str, ...]:
    """The 3-line memo shown beside « Ouvrir la page du DCE » (spec § 4.1)."""
    if platform == "aws":
        return (
            "1. Cliquez sur « retirer le DCE en mode anonyme ».",
            "2. Tapez le code affiché, puis « Retrait anonyme ».",
            "3. Enregistrez tous les fichiers et glissez-les ci-dessous.",
        )
    if platform == "achatpublic":
        return (
            "1. Sur la fiche, ouvrez « Dossier de consultation ».",
            (
                "2. Connectez-vous ou choisissez le retrait sans compte, puis répondez à la "
                "vérification."
            ),
            _DROP,
        )
    if platform == "e_marchespublics":
        return (
            "1. Cliquez sur « Accédez au dossier de manière anonyme ».",
            "2. Recopiez le code de vérification.",
            _DROP,
        )
    if platform == "atexo":  # the robot is switched off, or did not find it
        word = search_word(reference)
        find = "Trouvez la consultation" + (f" (référence : {word})" if word else "")
        return (
            (
                f"1. {find}, puis cliquez sur « Dossier de consultation »."
                if home_only
                else "1. Cliquez sur « Dossier de consultation »."
            ),
            (
                "2. Choisissez le téléchargement anonyme ou identifiez-vous, acceptez les "
                "conditions, puis « Valider » et « Télécharger le Dossier de consultation »."
            ),
            _DROP,
        )
    found = (
        f"1. Trouvez la consultation (référence : {reference})."
        if reference
        else ("1. Trouvez la consultation.")
    )
    return (found, "2. Téléchargez le dossier de consultation.", _DROP)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def watch_state(
    facts: PageFacts, now: datetime, failures: int = 0, stopped: bool = False
) -> dict[str, Any]:
    """The shape of ``bids.dce_watch``."""
    return {
        "size_label": facts.size_label,
        "deadline_at": _iso(facts.deadline_at),
        "checked_at": now.isoformat(),
        "failures": failures,
        "stopped": stopped,
    }


def watch_change(previous: dict[str, Any] | None, facts: PageFacts) -> Change:
    """A value missing on either side is never a change (no false alert)."""
    if not previous:
        return Change(False, False, None)
    old_size = previous.get("size_label")
    size_changed = bool(old_size and facts.size_label and old_size != facts.size_label)
    old_raw = previous.get("deadline_at")
    old_deadline = datetime.fromisoformat(old_raw) if old_raw else None
    deadline_changed = bool(
        old_deadline and facts.deadline_at and old_deadline != facts.deadline_at
    )
    return Change(size_changed, deadline_changed, facts.deadline_at if deadline_changed else None)
