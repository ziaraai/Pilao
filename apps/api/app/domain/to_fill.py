"""The step « À remplir » (ADR-100), pure rules: what comes back in almost every tender, what this
DCE asks besides (read in the requirements of its analysis, without the AI), which question a
``[À COMPLÉTER : …]`` of the memoir repeats, and the promises with a figure to confirm.

Strict on purpose: a marker is filed under a question only when all its words belong to it, so
an answer is never written where something else was asked."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from app.domain.essentials import USUAL_COMMITMENTS, usual_commitment
from app.domain.memoir_checks import marker_key
from app.domain.promises import measures

Theme = Literal["team", "trainings", "references", "means", "commitments", "company", "market"]
THEMES: tuple[Theme, ...] = (
    "team",
    "trainings",
    "references",
    "means",
    "commitments",
    "company",
    "market",
)
# Where the answer is given: in words, or by adding a line to a list of the profile or a file
Form = Literal["words", "staff", "equipment", "product", "reference", "vault"]
Keep = Literal["people", "commitment", "fact"]


@dataclass(frozen=True)
class Question:
    theme: Theme
    label: str
    help: str
    example: str | None = None
    asked: str | None = None  # how a DCE asks it, on plain words; None: asked every time
    form: Form = "words"
    keep: Keep | None = None  # where the answer serves the next tenders; None: this one only
    about: str | None = None  # how a marker of the memoir names it…
    words: str = ""  # … and every word such a marker may hold


def _training(label: str, asked: str) -> Question:
    help_ = (
        "Déposez l'attestation dans le coffre-fort : Pilao la cite et la joint si on la demande."
    )
    return Question("trainings", label, help_, asked=asked, form="vault")


_PROMISED = "Ce que vous acceptez de tenir. Pilao l'écrira tel quel dans le mémoire."
_ASKED_PROMISES = {
    "waste": r"\bdechets?\b.*\b(tri|trie\w*|valoris\w+|recycl\w+)\b"
    r"|\b(tri|valorisation|recyclage) (des dechets|selectif)\b",
    "reinforcement": r"\brenforts?\b",
}

QUESTIONS: dict[str, Question] = {
    "site_manager": Question(
        "team",
        "Responsable du chantier",
        "La personne que l'acheteur appellera. Donnez son nom si elle est d'accord.",
        "Claire Morel, responsable de secteur, 14 ans d'expérience",
        keep="people",
        about=r"\bresponsable\b",
        words="responsable prenom experience chantier site marche secteur titulaire designe charge",
    ),
    "deputy": Question(
        "team",
        "Suppléant du responsable",
        "La personne qui prend le relais en cas d'absence. Donnez son nom si elle est d'accord.",
        "Paul Girard, chef d'équipe, 6 ans d'expérience",
        keep="people",
        about=r"\b(supplean\w+|adjoint)\b",
        words="suppleant suppleance adjoint prenom experience responsable chantier site marche absence "
        "secteur",
    ),
    "staff": Question(
        "team",
        "Nombre de personnes par métier",
        "Combien d'agents, de chefs d'équipe, de laveurs de vitres dans l'entreprise ?",
        form="staff",
    ),
    "agents": Question(
        "team",
        "Agents sur ce marché",
        "Combien de personnes chaque jour, et à quel moment ? Pour ce dossier seulement.",
        "6 agents le matin, 2 l'après-midi",
        about=r"\b(agents?|effectifs?|personnel|personnes)\b.*\b(affecte\w*|prevu\w*)\b",
        words="agents effectif personnel personnes affecte prevu nombre site marche chantier total poste",
    ),
    "training:sst": _training(
        "Sauveteur secouriste du travail (SST)",
        r"\b(sst|sauveteurs? secouristes?|secouristes? du travail)\b",
    ),
    "training:caces": _training("CACES", r"\b(caces|caristes?|nacelles?)\b"),
    "training:height": _training(
        "Travail en hauteur", r"\b(travail|travaux|acces|interventions?) en hauteur\b"
    ),
    "training:electrical": _training("Habilitation électrique", r"\bhabilit\w+ electri"),
    "references": Question(
        "references",
        "Trois chantiers semblables",
        "Des clients pour qui vous avez déjà fait ce travail, ces trois dernières années.",
        form="reference",
    ),
    "equipment": Question(
        "means",
        "Machines et matériel",
        "Les machines que vous utilisez : type, marque, modèle, nombre.",
        form="equipment",
    ),
    "products": Question(
        "means",
        "Produits d'entretien",
        "Les produits que vous utilisez, avec leur fiche de sécurité si vous l'avez.",
        asked=r"\b(produits?|ecolabels?|detergents?|desinfectants?)\b",
        form="product",
    ),
    **{
        f"commitment:{key}": Question(
            "commitments",
            usual.label,
            _PROMISED,
            usual.example,
            asked=_ASKED_PROMISES.get(key),
            keep="commitment",
        )
        for key, usual in USUAL_COMMITMENTS.items()
        if key != "noise"  # a figure of the machines, asked on their own line
    },
    "on_call": Question(
        "market",
        "Astreinte et demandes urgentes",
        "Qui répond en dehors des horaires, et en combien de temps ?",
        "un numéro joignable 7 j / 7, un agent sur place sous 2 heures",
        asked=r"\b(astreintes?|interventions? (d |en )?urgen\w+|en (cas d )?urgence"
        r"|demandes? urgentes?)\b",
        keep="fact",
        about=r"\b(astreintes?|urgen\w+)\b",
        words="astreinte urgence urgente numero horaires telephone delai intervention joignable demandes",
    ),
    "quality": Question(
        "market",
        "Contrôle de la qualité",
        "Qui contrôle, tous les combien, et ce que l'acheteur reçoit.",
        "un contrôle par mois avec vous, noté sur une grille, compte rendu sous 48 h",
        asked=r"\b(autocontroles?|controles? (\w+ ){0,3}qualite)\b",
        keep="fact",
        about=r"\b(autocontroles?|controles? (\w+ ){0,3}qualite)\b",
        words="autocontrole controle qualite frequence modalites organisation contradictoire",
    ),
    "local_team": Question(
        "market",
        "Équipe locale ou logement",
        "D'où viennent les agents : une agence proche, une équipe locale, un logement sur place ?",
        "agence à 15 km, trois agents habitent la commune",
        asked=r"\b(agences? (locales?|a proximite|de proximite)|implantation (locale|geographique)"
        r"|equipes? locales?|logement (du|des) (personnel|agents|salaries))\b",
        about=r"\b(agences?|implantation|equipes? locales?|logement)\b",
        words="agence implantation equipe logement locale proximite personnel agents adresse distance "
        "site geographique",
    ),
    "insertion": Question(
        "market",
        "Heures d'insertion",
        "Combien d'heures, et avec quelle structure (association, entreprise d'insertion) ?",
        "120 heures par an avec une entreprise d'insertion du département",
        asked=r"\b(insertion (sociale|professionnelle|par)|heures d insertion"
        r"|clauses? (sociales?|d insertion))\b",
        about=r"\binsertion\b",
        words="insertion nombre heures annuel structure partenaire professionnelle sociale",
    ),
}
# Asked line by line, for the machines whose noise the profile does not say
NOISE = "noise"
_ASKED = {k: q.asked for k, q in QUESTIONS.items() if q.asked} | {
    NOISE: r"\b(bruit|sonores?|decibels?|db|acoustiques?)\b"
}


@dataclass(frozen=True)
class Asked:
    """A sentence of the DCE, and where it is written."""

    text: str
    file: str | None
    page: int | None

    def about(self, question: Question) -> bool:
        return bool(question.asked and re.search(question.asked, marker_key(self.text)))


def asked_by(sentences: Iterable[Asked]) -> dict[str, Asked]:
    """What this DCE asks besides the usual, each with the first sentence that asks it."""
    found: dict[str, Asked] = {}
    for sentence in sentences:
        plain = marker_key(sentence.text)
        for key, pattern in _ASKED.items():
            if key not in found and re.search(pattern, plain):
                found[key] = sentence
    return found


def question_of(marker: str) -> str | None:
    """The question a marker of the memoir repeats; None when it asks something of its own."""
    if key := usual_commitment(marker):
        return f"commitment:{key}" if f"commitment:{key}" in QUESTIONS else None
    plain = marker_key(marker)
    if " par " in f" {plain} ":  # « par bâtiment »: one answer is not enough
        return None
    for key in ("deputy", *QUESTIONS):  # « suppléant du responsable » is the deputy
        q = QUESTIONS[key]
        if q.about is None or not re.search(q.about, plain):
            continue
        known = {w[:5] for w in q.words.split()}
        if all(len(w) < 4 or w[:5] in known for w in plain.split()):
            return key
    return None


_KEPT_IN: dict[Keep, str] = {
    "people": "Profil, encadrement",
    "commitment": "Profil, engagements",
    "fact": "Profil, autres informations",
}


def kept_elsewhere(key: str) -> str | None:
    """Where an answer serves the next tenders; None: it is worth for this one only."""
    question = QUESTIONS.get(key)
    return _KEPT_IN[question.keep] if question and question.keep else None


# only what makes a noise is asked its level: not a trolley nor a scaffold
_NOISY = re.compile(
    r"\b(autolaveu|monobross|aspir|laveu|balayeu|nettoyeu|injecteu|extracteu|souffl|surpress"
    r"|compress|generat|tondeu|debroussail|machine|haute pression|ponceu|decapeu)"
)


def noisy(machine: str) -> bool:
    return bool(_NOISY.search(marker_key(machine)))


_THIS_TENDER = re.compile(
    r"\b(marche|consultation|lots?|sites?|batiments?|acheteur|affecte\w*|affectation|designe\w*"
    r"|volume horaire|planning|dates?|demarrage|notification)\b"
)


def this_tender_only(marker: str) -> bool:
    """« date de démarrage »: worth for this tender, so it is not kept for the next ones."""
    return bool(_THIS_TENDER.search(marker_key(marker)))


# ---------- the promises of the memoir --------------------------------------------------------

_MEASURE = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:%|dB(?:\s?\(A\))?|(?:heures?|h|minutes?|min|jours?|semaines?)\b)",
    re.IGNORECASE,
)
# « la reprise du personnel » is not a work done again
_ANOTHER = r"\brepris\w* (du |des |de |d )?(personnel|agent|salarie|contrat|activite|service|travail|cours)"


def _fits(key: str, measure: str) -> bool:
    if key == "waste":
        return measure.endswith("%")
    if key == "noise":
        return "db" in measure.lower()
    return not measure.endswith("%") and "db" not in measure.lower()


def promise_in(sentence: str) -> tuple[str, str] | None:
    """« … est reprise sous 24 heures »: the usual promise it makes and its figure, when there is
    one subject and one figure."""
    plain, figures = marker_key(sentence), _MEASURE.findall(sentence)
    subjects = [k for k, usual in USUAL_COMMITMENTS.items() if re.search(usual.about, plain)]
    if len(subjects) != 1 or len(figures) != 1 or re.search(_ANOTHER, plain):
        return None
    key, figure = subjects[0], str(figures[0]).strip()
    return (key, figure) if _fits(key, figure) else None


_PARTS = re.compile(r"((?<=[.!?])\s+|\n|\|)")  # sentences, lines, cells of a table


def change_promise(markdown: str, key: str, old: str, new: str) -> str:
    """The figure of a promise changed in the sentences that make it, and nowhere else."""

    def changed(part: str) -> str:
        found = promise_in(part)
        if found is None or found[0] != key or measures(found[1]) != measures(old):
            return part
        return part.replace(found[1], new, 1)

    return "".join(changed(part) for part in _PARTS.split(markdown))


def swap(markdown: str, old: str, new: str, times: int) -> str | None:
    """An answer replaced where Pilao wrote it; None when the text was changed since: it is not
    found as many times as it was written."""
    pattern = re.compile(rf"(?<!\w){re.escape(old)}(?!\w)")
    if len(pattern.findall(markdown)) != times:
        return None
    return pattern.sub(lambda _: new, markdown)


# ---------- a person said in a few words ------------------------------------------------------


@dataclass(frozen=True)
class PersonSaid:
    name: str
    job_title: str | None
    years_total: int | None
    years_company: int | None


_CIVILITY = re.compile(r"^(M\.|Mr\.?|Mme|Mlle|Monsieur|Madame)\s+", re.IGNORECASE)


def person_said(text: str) -> PersonSaid:
    """« Paul Girard, chef d'équipe, 6 ans d'expérience »: the fields of the profile, for the
    person to check before anything is kept."""
    parts = [p.strip(" .") for p in re.split(r"[,;()\n]", _CIVILITY.sub("", text.strip()))]
    name, *rest = [p for p in parts if p] or [""]
    here = re.search(r"\bdont (\d+)", text)
    total = re.search(r"\b(\d+) ans\b", text)
    return PersonSaid(
        name,
        next((p for p in rest if not re.search(r"\d", p)), None),
        int(total[1]) if total else None,
        int(here[1]) if here else None,
    )
