"""Which appointment times are allowed. Pure functions: no database, no clock."""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Literal

from receptionist.config import CLINIC_TZ

STEP = timedelta(minutes=15)  # appointments start on the quarter hour
LEAD_TIME = timedelta(hours=2)  # normal appointments: not sooner than this
HORIZON = timedelta(days=90)  # and not later than this
# The morning session runs until 12:30, so a 12:00 start is still "morning".
AFTERNOON_FROM = time(12, 30)

PartOfDay = Literal["morning", "afternoon"]


class SlotProblem(StrEnum):
    IN_PAST = "in_past"
    TOO_SOON = "too_soon"
    TOO_FAR = "too_far"
    CLOSED = "closed"  # outside opening hours or on a closure day
    NOT_ON_GRID = "not_on_grid"


@dataclass(frozen=True)
class Period:
    start: datetime
    end: datetime

    def overlaps(self, other: "Period") -> bool:
        return self.start < other.end and other.start < self.end


@dataclass(frozen=True)
class Calendar:
    """Opening hours per weekday (0 = Monday) and closed date ranges (both ends included)."""

    hours: Mapping[int, Sequence[tuple[time, time]]]
    closures: Sequence[tuple[date, date]]

    def periods_on(self, day: date) -> list[Period]:
        if any(start <= day <= end for start, end in self.closures):
            return []
        return [
            Period(
                datetime.combine(day, opens, CLINIC_TZ), datetime.combine(day, closes, CLINIC_TZ)
            )
            for opens, closes in sorted(self.hours.get(day.weekday(), []))
        ]


@dataclass(frozen=True)
class Candidate:
    dentist_id: int
    start: datetime
    end: datetime


def earliest_start(now: datetime, urgent: bool) -> datetime:
    """Now (urgent) or now + lead time, rounded up to the next quarter hour."""
    t = now.astimezone(CLINIC_TZ) + (timedelta(0) if urgent else LEAD_TIME)
    t = t.replace(second=0, microsecond=0) + (
        timedelta(minutes=1) if t.second or t.microsecond else timedelta(0)
    )
    extra = (-t.minute) % 15
    return t + timedelta(minutes=extra)


def check_slot(
    calendar: Calendar, start: datetime, end: datetime, now: datetime, urgent: bool
) -> SlotProblem | None:
    if start <= now:
        return SlotProblem.IN_PAST
    if start < earliest_start(now, urgent):
        return SlotProblem.TOO_SOON
    if start > now + HORIZON:
        return SlotProblem.TOO_FAR
    local = start.astimezone(CLINIC_TZ)
    if local.minute % 15 or local.second:
        return SlotProblem.NOT_ON_GRID
    slot = Period(start, end)
    if not any(
        p.start <= slot.start and slot.end <= p.end for p in calendar.periods_on(local.date())
    ):
        return SlotProblem.CLOSED
    return None


def _starts(period: Period, earliest: datetime, duration: timedelta) -> Iterator[datetime]:
    t = max(period.start, earliest)
    t += timedelta(minutes=(-t.astimezone(CLINIC_TZ).minute) % 15)
    while t + duration <= period.end:
        yield t
        t += STEP


def find_candidates(
    calendar: Calendar,
    *,
    dentists: Sequence[int],
    busy: Mapping[int, Sequence[Period]],
    duration: timedelta,
    now: datetime,
    urgent: bool,
    date_from: date,
    date_to: date,
    part_of_day: PartOfDay | None = None,
    limit: int = 3,
) -> list[Candidate]:
    """Free times, earliest first.

    Normal appointments: at most one per half day, so callers get a real choice. Urgent ones:
    simply the earliest times.
    """
    earliest = earliest_start(now, urgent)
    last_day = min(date_to, (now + HORIZON).astimezone(CLINIC_TZ).date())
    found: list[Candidate] = []
    seen_half_days: set[tuple[date, bool]] = set()
    day = max(date_from, now.astimezone(CLINIC_TZ).date())
    while day <= last_day and len(found) < limit:
        for period in calendar.periods_on(day):
            for start in _starts(period, earliest, duration):
                local = start.astimezone(CLINIC_TZ)
                morning = local.time() < AFTERNOON_FROM
                if part_of_day and morning != (part_of_day == "morning"):
                    continue
                if not urgent and (day, morning) in seen_half_days:
                    continue
                slot = Period(start, start + duration)
                free = next(
                    (d for d in dentists if not any(slot.overlaps(b) for b in busy.get(d, []))),
                    None,
                )
                if free is None:
                    continue
                found.append(Candidate(free, slot.start, slot.end))
                seen_half_days.add((day, morning))
                if len(found) == limit:
                    return found
        day += timedelta(days=1)
    return found
