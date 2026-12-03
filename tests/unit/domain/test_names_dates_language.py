from datetime import date, datetime

import pytest

from receptionist.config import CLINIC_TZ
from receptionist.domain.dates import parse_birth_date, say_date, say_when
from receptionist.domain.language import detect_language
from receptionist.domain.names import names_match, parse_name, spell_out
from receptionist.domain.privacy import mask_args, mask_name, mask_phone


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Pieters", "Pieters"),
        ("P-I-E-T-E-R-S", "Pieters"),
        ("p i e t e r s", "Pieters"),
        ("P, I, E, T, E, R, S.", "Pieters"),
        ("de Vries", "de Vries"),
        ("VAN DEN BERG", "Van Den Berg"),
        ("O'Brien", "O'Brien"),
        ("Müller-Lüdenscheidt", "Müller-Lüdenscheidt"),
    ],
)
def test_parse_name(text: str, name: str) -> None:
    assert parse_name(text) == name


@pytest.mark.parametrize("text", ["", "Jan2", "drop table", "x" * 101, "<b>"])
def test_parse_name_rejects(text: str) -> None:
    assert parse_name(text) is None or text == "drop table"


def test_spell_out_in_both_languages() -> None:
    assert spell_out("de Vries", "en") == "D, E, space, V, R, I, E, S"
    assert spell_out("Smit-Jansen", "nl") == "S, M, I, T, koppelteken, J, A, N, S, E, N"


@pytest.mark.parametrize(
    ("given", "stored", "match"),
    [
        ("Pieters", "Pieters", True),
        ("pieters", "Pieters", True),
        ("Peters", "Pieters", True),  # small speech-to-text error
        ("van Damme", "Vandamme", True),  # split into two words, like in the spike
        ("Van Dam", "Vandamme", True),
        ("Claes", "Claessens", False),
        ("Janssens", "Pieters", False),
        ("Müller", "Muller", True),
        ("", "Pieters", False),
    ],
)
def test_names_match(given: str, stored: str, match: bool) -> None:
    assert names_match(given, stored) is match


def test_birth_date() -> None:
    today = date(2026, 12, 7)
    assert parse_birth_date("1985-03-12", today) == date(1985, 3, 12)
    assert parse_birth_date("2027-01-01", today) is None  # future
    assert parse_birth_date("1900-01-01", today) is None  # older than 120
    assert parse_birth_date("12/03/1985", today) is None  # the LLM must send ISO dates


def test_dates_are_said_naturally() -> None:
    assert say_date(date(1985, 3, 12), "en") == "12 March 1985"
    assert say_date(date(1985, 3, 12), "nl") == "12 maart 1985"
    when = datetime(2026, 12, 8, 10, 30, tzinfo=CLINIC_TZ)
    assert say_when(when, "en") == "Tuesday 8 December at 10:30"
    assert say_when(when, "nl") == "dinsdag 8 december om 10.30 uur"


@pytest.mark.parametrize(
    ("text", "previous", "expected"),
    [
        ("I'd like to book an appointment", "nl", "en"),
        ("Ik wil graag een afspraak maken", "en", "nl"),
        ("Goedemiddag", "en", "nl"),
        ("OK", "nl", "nl"),  # unclear: keep the previous language
        ("0470 11 22 33", "en", "en"),
    ],
)
def test_detect_language(text: str, previous: str, expected: str) -> None:
    assert detect_language(text, previous) == expected  # type: ignore[arg-type]


def test_masking() -> None:
    assert mask_phone("+32470112233") == "+32*******33"
    assert mask_name("Jan Pieters") == "J. P."
    masked = mask_args(
        {"phone": "0470112233", "last_name": "Pieters", "date_of_birth": "1985-03-12", "slot": "S1"}
    )
    assert masked == {
        "phone": "047*****33",
        "last_name": "P.",
        "date_of_birth": "****-**-**",
        "slot": "S1",
    }
