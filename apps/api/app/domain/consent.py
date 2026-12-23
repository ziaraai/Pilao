"""« Oui » (ADR-077): what leaves the company, or cannot be undone, waits for the person's own
yes to the assistant's question. The words are read here, never by the model."""

import re
import unicodedata

# a yes in the languages Pilao is spoken to in (and in Darija), as normalised below
_YES = [
    "oui",
    "ouais",
    "ouaip",
    "ok",
    "okay",
    "okey",
    "dac",
    "daccord",
    "d_accord",
    "vas_y",
    "vazy",
    "allez",
    "allez_y",
    "go",
    "c_est_bon",
    "bien_sur",
    "parfait",
    "exact",
    "exactement",
    "tout_a_fait",
    "confirme",
    "confirmer",
    "je_confirme",
    "valide",
    "valider",
    "envoie",
    "envoi",
    "envoyer",
    "envoyez",
    "envoie_le",
    "envoie_la",
    "fais_le",
    "faites_le",
    "fais_la",
    "emets",
    "passe_la",
    "lance",
    "yes",
    "yeah",
    "yep",
    "sure",
    "please",
    "send_it",
    "do_it",
    "go_ahead",
    "confirm",
    "correct",
    "si",
    "por_favor",
    "claro",
    "vale",
    "de_acuerdo",
    "adelante",
    "envialo",
    "confirmo",
    "sim",
    "certo",
    "pode",
    "envie",
    "manda",
    "esta_bem",
    "evet",
    "tamam",
    "olur",
    "gonder",
    "onayliyorum",
    "wah",
    "ayh",
    "iwa",
    "saha",
    "sah",
    "naam",
    "na3am",
    "akid",
    "ab3at",
    "ab3atha",
    "b3at",
    "نعم",
    "ايه",
    "ايوا",
    "ايوه",
    "واه",
    "اه",
    "اوكي",
    "اوك",
    "صح",
    "صحيح",
    "صحا",
    "يلا",
    "ابعث",
    "ابعثه",
    "ابعثها",
    "ابعت",
    "بعث",
    "بعثه",
    "بعثها",
    "ارسل",
    "ارسله",
    "ارسلها",
    "موافق",
    "تمام",
    "اكيد",
    "ديرها",
    "ديره",
    "اعملها",
    "اعمله",
    "واخا",
    "مليح",
    "مزيان",
    "اوكاي",
    "قو",
]
# what takes it back, or asks for something else first
_NO = [
    "non",
    "nan",
    "nope",
    "pas",
    "jamais",
    "stop",
    "arrete",
    "annule",
    "annuler",
    "attends",
    "attend",
    "attendez",
    "plutot",
    "sauf",
    "mais",
    "change",
    "changer",
    "modifie",
    "corrige",
    "laisse",
    "oublie",
    "plus_tard",
    "aucun",
    "faux",
    "no",
    "not",
    "dont",
    "don_t",
    "never",
    "wait",
    "cancel",
    "but",
    "instead",
    "later",
    "wrong",
    "nao",
    "nunca",
    "espera",
    "espere",
    "pero",
    "mas",
    "cancela",
    "cancelar",
    "hayir",
    "dur",
    "bekle",
    "iptal",
    "degil",
    "ama",
    "lala",
    "makach",
    "mazal",
    "لا",
    "لالا",
    "ماشي",
    "مش",
    "مو",
    "موش",
    "حبس",
    "استنى",
    "استنا",
    "انتظر",
    "بلاش",
    "خلي",
    "خليه",
    "خليها",
    "بصح",
    "ولكن",
    "لكن",
    "مازال",
    "غلط",
    "الغي",
    "بدل",
]
# around a yes: they add nothing to it
_FILLERS = set("""
    alors bien bon merci beaucoup s il elle te vous plait plaint svp stp et euh heu ah eh hein
    voila tu peux pouvez je veux j tout de suite maintenant immediatement direct directement
    le la les l lui leur ca cela c est y a au du d un une ce cet cette mon ma chef super nickel
    please thanks thank you it now just that the to him her them right away can is good fine
    gracias lo ya ahora muchas obrigado obrigada agora pode por favor o
    tesekkurler lutfen hemen simdi
    شكرا بارك الله فيك من فضلك برك خلاص هيا يا خويا اخي الان دوكا دوك ليه ليها لهم له لها
    انا هذا هذه هاد هذي هذاك و في الى ان شاء انشاء انشاالله نتاعه نتاعها
    الايميل ليميل تقدر تبعثه تبعثها تبعث
    """.split())  # noqa: SIM905
# the same document, said in Darija: the question itself is in French
_SAME = {
    "devis": {"الدوفي", "دوفي", "الدوفيس"},
    "facture": {"الفاتوره", "الفاتورة", "الفاكتور", "فاكتور"},
    "commande": {"الكوموند", "الكموند", "الطلبيه", "الطلبية"},
}
_NOT_A_NO = ("pas de probleme", "pas de souci", "pas de soucis", "pourquoi pas", "no problem")


def _plain(text: str) -> str:
    flat = unicodedata.normalize("NFKD", text.casefold())
    flat = "".join(c for c in flat if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+|_", " ", flat).split())


def _holds(text: str, words: list[str]) -> bool:
    return any(f" {w.replace('_', ' ')} " in f" {text} " for w in words)


def _without(text: str, words: list[str]) -> list[str]:
    """The words left once these are taken away, the longest first."""
    left = f" {text.replace(' ', '  ')} "
    for word in sorted(words, key=len, reverse=True):
        left = left.replace(f" {word.replace('_', '  ')} ", " ")
    return left.split()


def agrees(text: str, asked: str = "") -> bool:
    """A plain yes to what was ``asked``: nothing takes it back, and it adds nothing (another
    address, another day, another order). On a doubt, the question is asked again."""
    if "?" in text or "؟" in text:
        return False
    said = _plain(text)
    for idiom in _NOT_A_NO:
        said = said.replace(idiom, "ok")
    if not _holds(said, _YES) or _holds(said, _NO):
        return False
    question = set(_plain(asked).split())
    known = _FILLERS | question
    known = known.union(*(_SAME[word] for word in question if word in _SAME))
    return all(word in known for word in _without(said, _YES))
