"""Seed data: one fictional clinic with invented patients. Replaces all existing data.

Run: uv run receptionist-seed
"""

import logging
from datetime import date, datetime, time, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from receptionist.aio import run
from receptionist.config import CLINIC_TZ, Settings
from receptionist.db.models import (
    Appointment,
    AppointmentType,
    Base,
    Closure,
    Dentist,
    OpeningHours,
    Patient,
)
from receptionist.db.session import database_url, make_engine, make_session_factory

log = logging.getLogger(__name__)

DENTISTS = ["Dr. An Peeters", "Dr. Pieter Janssens", "Dr. Sofie Maes"]

# (code, minutes, English, Dutch, urgent)
APPOINTMENT_TYPES = [
    ("checkup", 30, "check-up", "controle", False),
    ("cleaning", 45, "cleaning", "tandreiniging", False),
    ("filling", 45, "filling", "vulling", False),
    ("consultation", 30, "consultation", "consultatie", False),
    ("emergency", 30, "urgent appointment", "spoedafspraak", True),
]

_MORNING = (time(8, 30), time(12, 30))
_AFTERNOON = (time(13, 30), time(18, 0))
# weekday (0 = Monday) -> opening periods. Wednesday afternoon and Sunday closed.
OPENING_HOURS = {
    0: [_MORNING, _AFTERNOON],
    1: [_MORNING, _AFTERNOON],
    2: [_MORNING],
    3: [_MORNING, _AFTERNOON],
    4: [_MORNING, _AFTERNOON],
    5: [(time(9, 0), time(12, 0))],
}

CLOSURES = [
    (date(2026, 12, 25), date(2026, 12, 26), "Christmas"),
    (date(2027, 1, 1), date(2027, 1, 1), "New Year"),
]

# Invented people and numbers. is_test=True: never send them a message.
# (first name, last name, phone, date of birth, language)
PATIENTS = [
    ("Jan", "Pieters", "+32470112233", date(1985, 3, 12), "nl"),
    ("Emma", "Claes", "+32478556677", date(1992, 7, 30), "nl"),
    ("Sophie", "de Vries", "+31612345678", date(1979, 11, 2), "nl"),
    ("Tom", "Walker", "+32490987654", date(1988, 1, 20), "en"),
    ("Sarah", "Wouters", "+32475001122", date(2001, 5, 5), "en"),
]

# (patient index, days ahead, local start time, type, dentist index)
APPOINTMENTS = [
    (0, 4, time(10, 0), "checkup", 0),
    (1, 9, time(14, 0), "cleaning", 1),
    (3, 1, time(16, 0), "filling", 2),
    (3, 15, time(9, 0), "checkup", 0),
]


def _open_day(start: date) -> date:
    """The first day on or after `start` with afternoon hours and no closure."""
    day = start
    while len(OPENING_HOURS.get(day.weekday(), [])) < 2 or any(
        a <= day <= b for a, b, _ in CLOSURES
    ):
        day += timedelta(days=1)
    return day


async def seed(session: AsyncSession, today: date) -> None:
    for table in reversed(Base.metadata.sorted_tables):
        await session.execute(delete(table))

    dentists = [Dentist(display_name=name) for name in DENTISTS]
    session.add_all(dentists)
    session.add_all(
        AppointmentType(code=c, duration_min=m, name_en=en, name_nl=nl, urgent=u)
        for c, m, en, nl, u in APPOINTMENT_TYPES
    )
    session.add_all(
        OpeningHours(weekday=day, opens=opens, closes=closes)
        for day, periods in OPENING_HOURS.items()
        for opens, closes in periods
    )
    session.add_all(Closure(start_date=a, end_date=b, reason=r) for a, b, r in CLOSURES)
    patients = [
        Patient(
            first_name=first,
            last_name=last,
            phone_e164=phone,
            date_of_birth=dob,
            language=lang,
            is_test=True,
        )
        for first, last, phone, dob, lang in PATIENTS
    ]
    session.add_all(patients)
    await session.flush()

    minutes = {c: m for c, m, *_ in APPOINTMENT_TYPES}
    for patient, days, start, code, dentist in APPOINTMENTS:
        starts = datetime.combine(_open_day(today + timedelta(days=days)), start, CLINIC_TZ)
        session.add(
            Appointment(
                patient_id=patients[patient].id,
                dentist_id=dentists[dentist].id,
                type_code=code,
                starts_at=starts,
                ends_at=starts + timedelta(minutes=minutes[code]),
            )
        )


async def _main() -> None:
    settings = Settings()
    if settings.app_env == "production":
        raise SystemExit("Refusing to seed: this deletes all data.")
    engine = make_engine(database_url(settings))
    async with make_session_factory(engine).begin() as session:
        await seed(session, datetime.now(CLINIC_TZ).date())
    await engine.dispose()
    log.info("Seeded %d patients and %d appointments.", len(PATIENTS), len(APPOINTMENTS))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    run(_main())
