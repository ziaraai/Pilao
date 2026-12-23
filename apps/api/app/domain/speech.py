"""What is said and what is heard, without any AI (ADR-071): the numbers said in words, an
answer made ready to be read aloud, the sound checked before it goes anywhere."""

import io
import re
import wave
from difflib import SequenceMatcher
from fnmatch import fnmatchcase

from app.domain.crm import normalize_name

# ---------- the numbers said in words ------------------------------------------------------

_UNITS = [
    "zéro",
    "un",
    "deux",
    "trois",
    "quatre",
    "cinq",
    "six",
    "sept",
    "huit",
    "neuf",
    "dix",
    "onze",
    "douze",
    "treize",
    "quatorze",
    "quinze",
    "seize",
]
_SMALL = {
    **{word: n for n, word in enumerate(_UNITS)},
    "zero": 0,
    "une": 1,
    "vingt": 20,
    "vingts": 20,
    "trente": 30,
    "quarante": 40,
    "cinquante": 50,
    "soixante": 60,
    "septante": 70,
    "huitante": 80,
    "octante": 80,
    "nonante": 90,
}
_GROUPS = {"mille": 1000, "million": 1_000_000, "millions": 1_000_000}
_WORD = re.compile(r"[^\W\d_]+")


class _Number:
    """A number being heard, word after word."""

    def __init__(self) -> None:
        self.total = 0
        self.part = 0  # under a thousand
        self.group = 1_000_000_000  # the last « mille » or « million »: the next is smaller
        self.heard = False

    def _room(self, value: int) -> bool:
        """« vingt » takes « trois »; « cinq » does not take « dix »: that is another number."""
        tail = self.part % 100
        if tail == 0:
            return True
        if tail in (60, 80):
            return value < 20
        if tail == 10:  # dix-sept, dix-huit, dix-neuf
            return value in (7, 8, 9)
        return tail % 10 == 0 and value < 10

    def takes(self, word: str) -> bool:
        if word in ("cent", "cents"):
            if self.part >= 100 or (self.part == 0 and self.heard and not self.total):
                return False
            self.part = max(self.part, 1) * 100
        elif word in _GROUPS:
            size = _GROUPS[word]
            if size >= self.group:
                return False
            self.total += max(self.part, 1) * size
            self.part, self.group = 0, size
        elif word in _SMALL:
            value = _SMALL[word]
            if value == 20 and self.part % 100 == 4:
                self.part += 76  # quatre-vingts
            elif not self.heard or (value and self._room(value)):
                self.part += value
            else:
                return False
        else:
            return False
        self.heard = True
        return True

    @property
    def value(self) -> int:
        return self.total + self.part


def _number_at(words: list[re.Match[str]], i: int, text: str) -> tuple[int, int] | None:
    """The number that starts at word ``i``: its value, and the word after it."""

    def joined(a: int, b: int) -> bool:
        return text[words[a].end() : words[b].start()].strip(" \u00a0\u202f") in ("", "-", "‑")

    number, j = _Number(), i
    while j < len(words) and (j == i or joined(j - 1, j)):
        word = words[j].group().lower()
        if word == "et" and number.heard and j + 1 < len(words) and joined(j, j + 1):
            following = words[j + 1].group().lower()  # vingt et un, soixante et onze
            joins = following in ("un", "une", "onze") and number.part % 100 >= 20
            if joins and number.takes(following):
                j += 2
                continue
            break
        if not number.takes(word):
            break
        j += 1
    return (number.value, j) if number.heard else None


def in_digits(text: str) -> str:
    """The same text with its numbers in digits: « quinze euros » as « 15 euros ». Only to
    compare with what Pilao holds: what the person said is shown as it was heard."""
    words = list(_WORD.finditer(text))
    out, at, i = [], 0, 0
    while i < len(words):
        rate = i > 0 and [w.group().lower() for w in words[i - 1 : i + 1]] == ["pour", "cent"]
        found = None if rate else _number_at(words, i, text)
        if found is None:
            i += 1
            continue
        value, after = found
        shown = str(value)
        following = [w.group().lower() for w in words[after : after + 3]]
        article = after == i + 1 and words[i].group().lower() in ("un", "une")
        if following[:1] == ["virgule"]:
            decimals = _number_at(words, after + 1, text)
            if decimals is not None:
                shown, after = f"{value},{decimals[0]}", decimals[1]
        elif following[:2] in (["et", "demi"], ["et", "demie"]):
            shown, after = f"{value},5", after + 2
        elif following[1:] in (["et", "demi"], ["et", "demie"]):  # deux heures et demie
            shown, after = f"{value},5 {words[after].group()}", after + 3
        elif article:  # « une facture »: nobody said the number 1
            i = after
            continue
        out += [text[at : words[i].start()], shown]
        at = words[after - 1].end()
        i = after
    return "".join([*out, text[at:]])


_EUROS_CENTS = re.compile(r"(\d)\s*(?:€|euros?)\s+(\d{2})(?!\d|\s*(?:€|%|euros?))")


def said_forms(text: str) -> tuple[str, str]:
    """A text as it is, and with every number as digits (« 12 euros 50 » is 12,50)."""
    return text, _EUROS_CENTS.sub(r"\1,\2 euros", in_digits(text))


# ---------- an answer read aloud -----------------------------------------------------------

LONGEST = 580  # characters read at once: about 40 seconds
_MORE = " La suite est à l'écran."
_SPACES = "\u00a0\u202f"


def _reference(found: re.Match[str]) -> str:
    return " ".join(str(int(part)) if part.isdigit() else part for part in found.group().split("-"))


def aloud(text: str) -> str:
    """An answer as one says it: « 936,00 € HT » is « 936 euros hors taxes »."""
    text = re.sub(f"[{_SPACES}]", " ", text)
    text = re.sub(r"(?<=\d) (?=\d{3}(?!\d))", "", text)  # 4 800 in one number
    text = re.sub(r"(\d),00(?!\d)", r"\1", text)
    text = re.sub(r"\b[A-Z]{1,10}-\d{4}-\d{1,6}\b", _reference, text)
    for written, said in (
        (r"\s*€\s*/\s*m²", " euros par mètre carré"),
        (r"\s*€\s*/\s*h\b", " euros de l'heure"),
        (r"(?<![\d,])([01])\s*€", r"\1 euro"),
        (r"\s*€", " euros"),
        (r"\bHT\b", "hors taxes"),
        (r"\bTTC\b", "toutes taxes comprises"),
        (r"\s*%", " pour cent"),
        (r"\s*m²", " mètres carrés"),
        (r"\s*m³", " mètres cubes"),
        (r"(?<=\d)\s*h\b", " heures"),
        (r"\b[nN]°\s*", "numéro "),
        (r"\s*·\s*", ", "),
        (r"(?<![.!?:;,])\s*\n+\s*", ". "),
    ):
        text = re.sub(written, said, text)
    text = " ".join(text.split())
    if len(text) <= LONGEST:
        return text
    kept = text[:LONGEST]
    end = max(kept.rfind(mark) for mark in (". ", "! ", "? "))
    if end > 0:
        return kept[: end + 1] + _MORE
    return kept.rsplit(" ", 1)[0].rstrip(",;:") + "." + _MORE


# ---------- the sound of a question --------------------------------------------------------

RATE = 16_000  # what the microphone's sound is brought to, on the device
SHORTEST = 0.3  # seconds: a finger that slipped


class BadSound(Exception):
    """Not a question said to a microphone."""


def sound_seconds(sound: bytes, longest: float) -> float:
    """How long the WAV lasts. Raises ``BadSound`` when it is not the one Pilao records (16 kHz,
    mono, 16 bits), is too short or too long."""
    try:
        with wave.open(io.BytesIO(sound)) as w:
            shape = (w.getframerate(), w.getnchannels(), w.getsampwidth())
            frames = w.getnframes()
            held = len(w.readframes(frames)) // 2
    except (wave.Error, EOFError, ValueError):
        raise BadSound("son illisible") from None
    if shape != (RATE, 1, 2):
        raise BadSound("format inattendu")
    seconds = held / RATE
    # the whole file counts, not what its header says: it is what the provider would be sent
    if not SHORTEST <= seconds or (len(sound) - 2048) / 2 / RATE > longest:
        raise BadSound("durée inattendue")
    if seconds > longest or abs(len(sound) - held * 2) > 2048:
        raise BadSound("durée inattendue")
    return seconds


def same_words(said: str, heard: str) -> bool:
    """The trial's sentence came back, but for a letter: the voice and the ear both work."""
    a, b = normalize_name(said).split(), normalize_name(heard).split()
    close = sum(1 for word in a if any(SequenceMatcher(None, word, o).ratio() >= 0.75 for o in b))
    return bool(b) and close >= 0.8 * len(a)


# ---------- the trial from the administration ----------------------------------------------

# a client's name and a word of the trade: what the assistant says and hears all day
TRIAL = "Bonjour, ici Pilao. Le devis de la résidence des Tilleuls est prêt."
TRIAL_SECONDS = 6
LIVE_TRIAL = "Bonjour, ici Pilao. La conversation en temps réel fonctionne."  # ADR-073


def _is_french(voice: str) -> bool:
    return bool({"fr", "french"} & set(re.split(r"[^a-z]+", voice.lower())))


def voices_to_try(known: tuple[str, ...], wanted: list[str]) -> list[str]:
    """The server's French voices that the model has, else those whose name says French; when
    the catalogue names none, the server's first."""
    found = [v for v in wanted if v in known] or [v for v in known if _is_french(v)]
    return (found or wanted[:1])[:2]


def models_to_try(known: list[str] | None, wanted: list[str]) -> list[str]:
    """The server's models in order, « * » standing for any of the catalogue. Without the
    catalogue, the ones it names."""
    out: list[str] = []
    for pattern in wanted:
        if "*" in pattern:
            out += [m for m in known or [] if fnmatchcase(m, pattern)]
        elif known is None or pattern in known:
            out.append(pattern)
    return list(dict.fromkeys(m for m in out if not m.endswith(":free")))[:4]
