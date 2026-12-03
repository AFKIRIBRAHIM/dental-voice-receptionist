from datetime import date, datetime, time, timedelta

import pytest

from receptionist.config import CLINIC_TZ
from receptionist.db.seed import CLOSURES, OPENING_HOURS
from receptionist.domain.scheduling import (
    Calendar,
    Period,
    SlotProblem,
    check_slot,
    earliest_start,
    find_candidates,
)
from receptionist.domain.triage import Symptom, Urgency, has_red_flag, triage

CAL = Calendar(hours=OPENING_HOURS, closures=[(a, b) for a, b, _ in CLOSURES])
MONDAY_9 = datetime(2026, 12, 7, 9, 0, tzinfo=CLINIC_TZ)
HALF_HOUR = timedelta(minutes=30)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=CLINIC_TZ)


def test_triage() -> None:
    assert triage([Symptom.SEVERE_PAIN, Symptom.BREATHING_DIFFICULTY]) == Urgency.LIFE_THREATENING
    assert triage([Symptom.BROKEN_TOOTH]) == Urgency.URGENT
    assert triage([Symptom.MILD_PAIN]) == Urgency.ROUTINE
    assert triage([]) == Urgency.ROUTINE


@pytest.mark.parametrize(
    ("text", "flag"),
    [
        ("I can't breathe properly", True),
        ("My cheek is swelling up to my eye", True),
        ("It keeps bleeding heavily", True),
        ("Ik kan moeilijk ademen", True),
        ("De zwelling gaat tot aan mijn oog", True),
        ("I broke a tooth and it hurts", False),
        ("Er is een vulling uitgevallen", False),
    ],
)
def test_red_flags(text: str, flag: bool) -> None:
    assert has_red_flag(text) is flag


def test_earliest_start_rounds_up_to_the_quarter() -> None:
    assert earliest_start(at(7, 9, 1), urgent=True) == at(7, 9, 15)
    assert earliest_start(at(7, 9, 0), urgent=True) == at(7, 9, 0)
    assert earliest_start(at(7, 9, 0), urgent=False) == at(7, 11, 0)


@pytest.mark.parametrize(
    ("start", "problem"),
    [
        (at(7, 14, 0), None),
        (at(7, 8, 0), SlotProblem.IN_PAST),
        (at(7, 10, 0), SlotProblem.TOO_SOON),  # less than 2 hours ahead
        (at(7, 12, 15), SlotProblem.CLOSED),  # runs into the lunch break
        (at(9, 14, 0), SlotProblem.CLOSED),  # Wednesday afternoon
        (at(13, 10, 0), SlotProblem.CLOSED),  # Sunday
        (at(25, 10, 0), SlotProblem.CLOSED),  # Christmas
        (at(7, 14, 10), SlotProblem.NOT_ON_GRID),
        (MONDAY_9 + timedelta(days=91), SlotProblem.TOO_FAR),
    ],
)
def test_check_slot(start: datetime, problem: SlotProblem | None) -> None:
    assert check_slot(CAL, start, start + HALF_HOUR, MONDAY_9, urgent=False) == problem


def test_urgent_may_be_soon() -> None:
    assert check_slot(CAL, at(7, 9, 30), at(7, 10, 0), MONDAY_9, urgent=True) is None


def test_candidates_spread_over_half_days() -> None:
    found = find_candidates(
        CAL,
        dentists=[1],
        busy={},
        duration=HALF_HOUR,
        now=MONDAY_9,
        urgent=False,
        date_from=date(2026, 12, 7),
        date_to=date(2026, 12, 31),
    )
    assert [c.start for c in found] == [at(7, 11, 0), at(7, 13, 30), at(8, 8, 30)]


def test_candidates_skip_busy_dentists_and_use_another() -> None:
    busy = {1: [Period(at(7, 11, 0), at(7, 12, 30))]}
    found = find_candidates(
        CAL,
        dentists=[1, 2],
        busy=busy,
        duration=HALF_HOUR,
        now=MONDAY_9,
        urgent=False,
        date_from=date(2026, 12, 7),
        date_to=date(2026, 12, 7),
        part_of_day="morning",
    )
    assert [(c.dentist_id, c.start) for c in found] == [(2, at(7, 11, 0))]


def test_urgent_candidates_are_the_earliest_times() -> None:
    found = find_candidates(
        CAL,
        dentists=[1],
        busy={},
        duration=HALF_HOUR,
        now=MONDAY_9,
        urgent=True,
        date_from=date(2026, 12, 7),
        date_to=date(2026, 12, 8),
    )
    assert [c.start.time() for c in found] == [time(9, 0), time(9, 15), time(9, 30)]


def test_afternoon_and_closed_days() -> None:
    found = find_candidates(
        CAL,
        dentists=[1],
        busy={},
        duration=HALF_HOUR,
        now=MONDAY_9,
        urgent=False,
        date_from=date(2026, 12, 9),  # Wednesday: closed in the afternoon
        date_to=date(2026, 12, 10),
        part_of_day="afternoon",
    )
    assert [c.start for c in found] == [at(10, 13, 30)]


def test_noon_start_is_still_morning() -> None:
    found = find_candidates(
        CAL,
        dentists=[1],
        busy={1: [Period(at(8, 8, 30), at(8, 12, 0))]},
        duration=HALF_HOUR,
        now=MONDAY_9,
        urgent=False,
        date_from=date(2026, 12, 8),
        date_to=date(2026, 12, 8),
        part_of_day="morning",
    )
    assert [c.start for c in found] == [at(8, 12, 0)]
