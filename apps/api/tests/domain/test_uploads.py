"""A DCE sent in small parts (ADR-065)."""

from app.domain.uploads import parts_of

MB = 2**20


def test_each_file_is_cut_in_parts_numbered_through_the_whole_deposit() -> None:
    assert parts_of([20 * MB, 5, 8 * MB], 8 * MB) == [
        (0, 8 * MB),
        (0, 8 * MB),
        (0, 4 * MB),
        (1, 5),
        (2, 8 * MB),
    ]


def test_nothing_to_send() -> None:
    assert parts_of([], 8 * MB) == []
