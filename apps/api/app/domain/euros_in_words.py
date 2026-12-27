"""An amount in French words, as an « acte d'engagement » asks it (« en toutes lettres »)."""

_UNITS = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf"]
_UNITS += ["dix", "onze", "douze", "treize", "quatorze", "quinze", "seize"]
_UNITS += ["dix-sept", "dix-huit", "dix-neuf"]
_TENS = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _under_hundred(n: int) -> str:
    if n < 20:
        return _UNITS[n]
    if n >= 80:
        return "quatre-vingts" if n == 80 else f"quatre-vingt-{_UNITS[n - 80]}"
    ten = 6 if n >= 70 else n // 10
    rest = n - ten * 10
    if rest == 0:
        return _TENS[ten]
    return f"{_TENS[ten]} et {_UNITS[rest]}" if rest in (1, 11) else f"{_TENS[ten]}-{_UNITS[rest]}"


def _under_thousand(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    if not hundreds:
        return _under_hundred(rest)
    head = "cent" if hundreds == 1 else f"{_UNITS[hundreds]} cent"
    if rest:
        return f"{head} {_under_hundred(rest)}"
    return head if hundreds == 1 else f"{head}s"


def _number(n: int) -> str:
    parts = []
    for size, name in ((10**9, "milliard"), (10**6, "million")):
        count, n = divmod(n, size)
        if count:
            parts.append(f"{_under_thousand(count)} {name}{'s' if count > 1 else ''}")
    thousands, n = divmod(n, 1000)
    if thousands:
        # « quatre-vingt mille », « deux cent mille »: no « s » before « mille »
        said = _under_thousand(thousands)
        if thousands % 100 == 80 or (thousands >= 200 and thousands % 100 == 0):
            said = said.removesuffix("s")
        parts.append("mille" if thousands == 1 else f"{said} mille")
    if n or not parts:
        parts.append(_under_thousand(n))
    return " ".join(parts)


def euros_in_words(cents: int) -> str:
    euros, rest = divmod(cents, 100)
    of = "d'" if euros >= 10**6 and euros % 10**6 == 0 else ""
    text = f"{_number(euros)} {of}euro{'s' if euros > 1 else ''}"
    return f"{text} et {_number(rest)} centime{'s' if rest > 1 else ''}" if rest else text
