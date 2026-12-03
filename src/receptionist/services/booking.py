"""Finding free times, and booking, rescheduling and cancelling appointments.

Callers own the transaction (`async with factory.begin()`); these functions only flush.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum

import psycopg
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from receptionist.config import CLINIC_TZ
from receptionist.db.models import Appointment, AppointmentType, Closure, Dentist, OpeningHours
from receptionist.domain.scheduling import (
    Calendar,
    PartOfDay,
    Period,
    check_slot,
    find_candidates,
)
from receptionist.knowledge import Lang
from receptionist.services.patients import VerifiedPatient

NORMAL_SEARCH_DAYS = 14
URGENT_SEARCH_DAYS = 2


class Problem(StrEnum):
    UNKNOWN_TYPE = "unknown_type"
    NOT_FOUND = "not_found"  # no such appointment for this patient
    NOT_CHANGEABLE = "not_changeable"  # cancelled, rescheduled or in the past
    SLOT_TAKEN = "slot_taken"
    PATIENT_BUSY = "patient_busy"  # the patient already has an appointment then
    # plus every domain.scheduling.SlotProblem value


class BookingError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Slot:
    dentist_id: int
    dentist_name: str
    type_code: str
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class AppointmentView:
    id: int
    type_code: str
    type_name_en: str
    type_name_nl: str
    dentist_name: str
    starts_at: datetime
    ends_at: datetime

    def type_name(self, lang: Lang) -> str:
        return self.type_name_en if lang == "en" else self.type_name_nl


@dataclass(frozen=True)
class Cancelled:
    appointment: AppointmentView
    late: bool  # inside the cancellation notice period


async def load_calendar(session: AsyncSession) -> Calendar:
    hours: dict[int, list[tuple[time, time]]] = defaultdict(list)
    for row in await session.scalars(select(OpeningHours)):
        hours[row.weekday].append((row.opens, row.closes))
    closures = [(c.start_date, c.end_date) for c in await session.scalars(select(Closure))]
    return Calendar(hours=dict(hours), closures=closures)


async def get_type(session: AsyncSession, code: str) -> AppointmentType:
    appointment_type = await session.get(AppointmentType, code)
    if appointment_type is None:
        raise BookingError(Problem.UNKNOWN_TYPE)
    return appointment_type


async def find_slots(
    session: AsyncSession,
    now: datetime,
    type_code: str,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    part_of_day: PartOfDay | None = None,
    limit: int = 3,
) -> list[Slot]:
    appointment_type = await get_type(session, type_code)
    urgent = appointment_type.urgent
    today = now.astimezone(CLINIC_TZ).date()
    start_day = max(date_from or today, today)
    days = URGENT_SEARCH_DAYS if urgent else NORMAL_SEARCH_DAYS
    end_day = date_to if date_to and date_to >= start_day else start_day + timedelta(days=days)

    dentists = {
        d.id: d.display_name
        for d in await session.scalars(select(Dentist).where(Dentist.active).order_by(Dentist.id))
    }
    range_start = datetime.combine(start_day, datetime.min.time(), CLINIC_TZ)
    range_end = datetime.combine(end_day + timedelta(days=1), datetime.min.time(), CLINIC_TZ)
    busy: dict[int, list[Period]] = defaultdict(list)
    for a in await session.scalars(
        select(Appointment).where(
            Appointment.status == "booked",
            Appointment.starts_at < range_end,
            Appointment.ends_at > range_start,
        )
    ):
        busy[a.dentist_id].append(Period(a.starts_at, a.ends_at))

    candidates = find_candidates(
        await load_calendar(session),
        dentists=list(dentists),
        busy=busy,
        duration=timedelta(minutes=appointment_type.duration_min),
        now=now,
        urgent=urgent,
        date_from=start_day,
        date_to=end_day,
        part_of_day=part_of_day,
        limit=limit,
    )
    return [
        Slot(c.dentist_id, dentists[c.dentist_id], type_code, c.start, c.end) for c in candidates
    ]


async def upcoming(
    session: AsyncSession, now: datetime, patient: VerifiedPatient
) -> list[AppointmentView]:
    rows = await session.scalars(
        select(Appointment)
        .where(
            Appointment.patient_id == patient.id,
            Appointment.status == "booked",
            Appointment.starts_at > now,
        )
        .order_by(Appointment.starts_at)
    )
    return [await _view(session, a) for a in rows]


async def book(
    session: AsyncSession,
    now: datetime,
    patient: VerifiedPatient,
    slot: Slot,
    reason: str | None = None,
) -> AppointmentView:
    """Check every rule again: the slot may have been offered minutes ago."""
    appointment_type = await get_type(session, slot.type_code)
    problem = check_slot(
        await load_calendar(session), slot.starts_at, slot.ends_at, now, appointment_type.urgent
    )
    if problem:
        raise BookingError(problem)
    if await _patient_busy(session, patient, slot):
        raise BookingError(Problem.PATIENT_BUSY)
    appointment = Appointment(
        patient_id=patient.id,
        dentist_id=slot.dentist_id,
        type_code=slot.type_code,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        reason=reason[:200] if reason else None,
    )
    try:
        # A savepoint, so a lost race leaves the outer transaction usable.
        async with session.begin_nested():
            session.add(appointment)
    except IntegrityError as e:
        if isinstance(e.orig, psycopg.errors.ExclusionViolation):
            raise BookingError(Problem.SLOT_TAKEN) from e
        raise
    return await _view(session, appointment)


async def reschedule(
    session: AsyncSession,
    now: datetime,
    patient: VerifiedPatient,
    appointment_id: int,
    slot: Slot,
) -> AppointmentView:
    old = await _changeable(session, now, patient, appointment_id)
    old.status = "rescheduled"  # frees the old time before the new one is checked
    await session.flush()
    new = await book(session, now, patient, slot, old.reason)
    old.replaced_by_id = new.id
    await session.flush()
    return new


async def cancel(
    session: AsyncSession,
    now: datetime,
    patient: VerifiedPatient,
    appointment_id: int,
    notice_hours: int,
) -> Cancelled:
    appointment = await _changeable(session, now, patient, appointment_id)
    appointment.status = "cancelled"
    await session.flush()
    late = appointment.starts_at - now < timedelta(hours=notice_hours)
    return Cancelled(await _view(session, appointment), late)


async def _changeable(
    session: AsyncSession, now: datetime, patient: VerifiedPatient, appointment_id: int
) -> Appointment:
    appointment = await session.get(Appointment, appointment_id, with_for_update=True)
    # Someone else's appointment looks the same as a missing one: no information leaks.
    if appointment is None or appointment.patient_id != patient.id:
        raise BookingError(Problem.NOT_FOUND)
    if appointment.status != "booked" or appointment.starts_at <= now:
        raise BookingError(Problem.NOT_CHANGEABLE)
    return appointment


async def _patient_busy(session: AsyncSession, patient: VerifiedPatient, slot: Slot) -> bool:
    clash = await session.scalar(
        select(Appointment.id).where(
            Appointment.patient_id == patient.id,
            Appointment.status == "booked",
            Appointment.starts_at < slot.ends_at,
            Appointment.ends_at > slot.starts_at,
        )
    )
    return clash is not None


async def _view(session: AsyncSession, appointment: Appointment) -> AppointmentView:
    appointment_type = await get_type(session, appointment.type_code)
    dentist = await session.get(Dentist, appointment.dentist_id)
    if dentist is None:  # impossible: foreign key
        raise RuntimeError(f"appointment {appointment.id} has no dentist")
    return AppointmentView(
        id=appointment.id,
        type_code=appointment.type_code,
        type_name_en=appointment_type.name_en,
        type_name_nl=appointment_type.name_nl,
        dentist_name=dentist.display_name,
        starts_at=appointment.starts_at,
        ends_at=appointment.ends_at,
    )
