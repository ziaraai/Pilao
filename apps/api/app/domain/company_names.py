"""Names of companies as people say them, against those of the registry (ADR-077)."""

import re

from app.domain.crm import normalize_name

_FORMS = frozenset(
    [
        "sa",
        "sas",
        "sasu",
        "sarl",
        "eurl",
        "sci",
        "snc",
        "scop",
        "scic",
        "selarl",
        "ei",
        "eirl",
        "gie",
        "ste",
        "societe",
    ]
)
_COMMUNE = re.compile(r"^(?:la )?(?:mairie|ville|commune)(?: de la| de| du| des| d)? ")
_SPELLED = re.compile(r"^((?:[a-z] ){2,5})(?=[a-z0-9]{2})")  # « S.A.R.L. Dupont »
# the first word tells a public body: « Pharmacie de l'Hôpital » is none
_PUBLIC = re.compile(
    r"^(?:la |le |les |l )?(?:mairie|ville|commune|communaute|metropole|departement|region|"
    r"prefecture|sous prefecture|ministere|consulat|ambassade|ecole|college|lycee|universite|"
    r"hopital|hopitaux|centre hospitalier|chu|ehpad|gendarmerie|commissariat|tribunal|caserne|"
    r"syndicat (?:mixte|intercommunal)|office public|conseil (?:departemental|regional)|crous|"
    r"rectorat|sdis|ccas|agence regionale|direction (?:departementale|regionale))\b"
)


def bare(name: str) -> str:
    """The name without its legal form, « mairie de » being « commune »."""
    words = normalize_name(name)
    spelled = _SPELLED.match(words)
    if spelled and spelled.group().replace(" ", "") in _FORMS:
        words = words[spelled.end() :]
    kept = " ".join(w for w in words.split() if w not in _FORMS) or words
    return _COMMUNE.sub("commune ", kept)


def looks_public(name: str) -> bool:
    return bool(_PUBLIC.match(normalize_name(name)))
