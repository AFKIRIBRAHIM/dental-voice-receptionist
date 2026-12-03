"""Dates and times: parsing, and saying them naturally in English or Dutch."""

from datetime import date, datetime

from receptionist.config import CLINIC_TZ
from receptionist.knowledge import Lang

MAX_AGE_YEARS = 120

_MONTHS = {
    "en": "January February March April May June July August September October November December",
    "nl": "januari februari maart april mei juni juli augustus september oktober november december",
}
_WEEKDAYS = {
    "en": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday",
    "nl": "maandag dinsdag woensdag donderdag vrijdag zaterdag zondag",
}


def month_name(month: int, lang: Lang) -> str:
    return _MONTHS[lang].split()[month - 1]


def weekday_name(weekday: int, lang: Lang) -> str:
    return _WEEKDAYS[lang].split()[weekday]


def parse_birth_date(value: str, today: date) -> date | None:
    """ISO date (YYYY-MM-DD), not in the future and at most 120 years ago."""
    try:
        parsed = date.fromisoformat(value.strip())
    except ValueError:
        return None
    oldest = today.replace(year=today.year - MAX_AGE_YEARS)
    return parsed if oldest <= parsed <= today else None


def say_date(d: date, lang: Lang) -> str:
    """'12 March 1985' / '12 maart 1985'."""
    return f"{d.day} {month_name(d.month, lang)} {d.year}"


def say_time(dt: datetime, lang: Lang) -> str:
    local = dt.astimezone(CLINIC_TZ)
    return f"{local:%H:%M}" if lang == "en" else f"{local.hour}.{local:%M} uur"


def say_when(dt: datetime, lang: Lang) -> str:
    """'Tuesday 8 December at 10:30' / 'dinsdag 8 december om 10.30 uur'."""
    local = dt.astimezone(CLINIC_TZ)
    day = f"{weekday_name(local.weekday(), lang)} {local.day} {month_name(local.month, lang)}"
    joiner = "at" if lang == "en" else "om"
    return f"{day} {joiner} {say_time(local, lang)}"
