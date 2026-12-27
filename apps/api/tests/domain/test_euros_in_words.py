import pytest

from app.domain.euros_in_words import euros_in_words


@pytest.mark.parametrize(
    ("cents", "words"),
    [
        (100, "un euro"),
        (0, "zéro euro"),
        (2_100, "vingt et un euros"),
        (7_100, "soixante et onze euros"),
        (8_000, "quatre-vingts euros"),
        (8_100, "quatre-vingt-un euros"),
        (9_900, "quatre-vingt-dix-neuf euros"),
        (20_000, "deux cents euros"),
        (20_300, "deux cent trois euros"),
        (100_000, "mille euros"),
        (8_000_000, "quatre-vingt mille euros"),
        (20_000_000, "deux cent mille euros"),
        (
            12_345_678,
            (
                "cent vingt-trois mille quatre cent cinquante-six euros et "
                "soixante-dix-huit centimes"
            ),
        ),
        (100_000_000, "un million d'euros"),
        (230_050_001, "deux millions trois cent mille cinq cents euros et un centime"),
        (8_000_000_000, "quatre-vingts millions d'euros"),
    ],
)
def test_an_amount_is_written_as_the_french_write_it(cents: int, words: str) -> None:
    assert euros_in_words(cents) == words
