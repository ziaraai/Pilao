"""A cell as Excel writes it on a French computer: what the person reads, never the raw number."""

from datetime import date, datetime, time, timedelta

import pytest

from app.domain.cell_text import cell_text

NB = "\u202f"  # between the thousands


@pytest.mark.parametrize(
    ("value", "how", "read"),
    [
        (None, "General", ""),
        ("Vitrerie", "General", "Vitrerie"),
        ("Vitrerie", "#,##0.00", "Vitrerie"),
        (12, "General", "12"),
        (2.5, "General", "2,5"),
        (0.1 + 0.2, "General", "0,3"),
        (1234567.891, "General", "1234567,891"),
        (1e-7, "General", "0,0000001"),
        (True, "General", "VRAI"),
        (False, "General", "FAUX"),
        ("#REF!", "0.00", "#REF!"),
        (12.345, "0", "12"),
        (12.5, "0", "13"),
        (12.345, "0.00", "12,35"),
        (3, "000", "003"),
        (1234.5, "#,##0.00", f"1{NB}234,50"),
        (1234.5, '#,##0.00\\ "€"', f"1{NB}234,50 €"),
        (1234.5, "#,##0.00 [$€-40C]", f"1{NB}234,50 €"),
        (-1234.5, "#,##0.00 €", f"-1{NB}234,50 €"),
        (-1234.5, "#,##0.00;[Red](#,##0.00)", f"(1{NB}234,50)"),
        (
            1234.5,
            '_-* #,##0.00\\ "€"_-;\\-* #,##0.00\\ "€"_-;_-* "-"??\\ "€"_-;_-@_-',
            f"1{NB}234,50 €",
        ),
        (0, '_-* #,##0.00\\ "€"_-;\\-* #,##0.00\\ "€"_-;_-* "-"??\\ "€"_-;_-@_-', "- €"),
        (0, "0.00;-0.00;", ""),
        (0.2, "0%", "20 %"),
        (0.055, "0.0%", "5,5 %"),
        (5, "#,##0.##", "5"),
        (5.25, "0.0#", "5,25"),
        (1500000, "0.0,,", "1,5"),
        (1500, '0 "m²"', "1500 m²"),
        (1500, '0" m²"', "1500 m²"),
        (12000, "0.00E+00", "1,20E+04"),
        (0.5, "# ?/?", "0,5"),
        (1e300, "General", "1E+300"),
        (1e300, "#,##0.00", "1E+300"),
        (float("inf"), "0.00", "inf"),
        (float("nan"), "General", "nan"),
        (timedelta(days=-1), "[h]:mm", "-24:00"),
        (-12, "0.00;-0.00;", "-12,00"),
        (-5, '_-* #,##0.00\\ "€"_-;\\-* #,##0.00\\ "€"_-;_-* "-"??\\ "€"_-;_-@_-', "-5,00 €"),
        (-5, "[$€-40C] #,##0.00", "-€ 5,00"),
        (-0.001, "0.00", "0,00"),
        (1234567, "# ##0", f"1{NB}234{NB}567"),  # as some French tools write it
        (12.5, 'General" m²"', "12,5 m²"),
        (12.5, "0.00 €/m²", "12,50 €/m²"),
        (3, '"sans objet"', "sans objet"),
        ("12", "@", "12"),
        (12, "@", "12"),
        (datetime(2027, 1, 15), "mm-dd-yy", "15/01/2027"),  # the short date of each computer
        (datetime(2027, 1, 15), "dd/mm/yyyy", "15/01/2027"),
        (datetime(2027, 1, 5), "d/m/yy", "5/1/27"),
        (datetime(2027, 1, 15), "[$-40C]d\\ mmmm\\ yyyy;@", "15 janvier 2027"),
        (datetime(2027, 1, 15), "dddd d mmm yyyy", "vendredi 15 janv. 2027"),
        (datetime(2027, 1, 15, 8, 5), "dd/mm/yyyy hh:mm", "15/01/2027 08:05"),
        (datetime(2027, 1, 15, 8, 5), "General", "15/01/2027 08:05"),
        (datetime(2027, 1, 15), "General", "15/01/2027"),
        (date(2027, 1, 15), "yyyy-mm-dd", "2027-01-15"),
        (datetime(2027, 1, 15, 8, 5, 9), "hh:mm:ss.0", "08:05:09"),
        (time(8, 5), "h:mm", "8:05"),
        (time(8, 5, 9), "hh:mm:ss", "08:05:09"),
        (time(14, 5), "h:mm AM/PM", "2:05 PM"),
        (timedelta(hours=37, minutes=30), "[h]:mm", "37:30"),
        (12.5, "n'importe quoi [", "12,5"),  # an unknown format: the number, never an error
    ],
)
def test_a_cell_is_read_as_excel_shows_it(value: object, how: str, read: str) -> None:
    assert cell_text(value, how) == read
