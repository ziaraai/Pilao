"""A deposit sent in small parts (ADR-065): how it is cut, the same on both sides
(``apps/web/lib/big-upload.ts``)."""

from collections.abc import Iterable


def parts_of(sizes: Iterable[int], part_bytes: int) -> list[tuple[int, int]]:
    """Every part of the deposit in its order, numbered from 0 through all the files: the file it
    belongs to and its exact size."""
    return [
        (n, min(part_bytes, size - start))
        for n, size in enumerate(sizes)
        for start in range(0, size, part_bytes)
    ]


def size_label(n: int) -> str:
    """« 180 Mo », « 1,3 Go »."""
    mo = n / 2**20
    if mo < 1000:
        return f"{max(round(mo), 1)} Mo"
    return f"{mo / 1024:.1f}".replace(".", ",").removesuffix(",0") + " Go"
