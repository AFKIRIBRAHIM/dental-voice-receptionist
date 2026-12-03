"""Services against Postgres, with the seed data and a fixed 'now' (Monday 7 Dec 2026, 09:00)."""

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from receptionist.config import CLINIC_TZ
from receptionist.db.models import Appointment, Conversation, ConversationTurn, Patient
from receptionist.domain.phone import Phone, parse_phone
from receptionist.knowledge import load_knowledge
from receptionist.services import booking, clinic_info, conversations, patients
from receptionist.services.booking import BookingError, Problem, Slot
from receptionist.services.patients import VerifiedPatient

pytestmark = pytest.mark.usefixtures("seeded")
Factory = async_sessionmaker[AsyncSession]


def phone(text: str) -> Phone:
    parsed = parse_phone(text)
    assert isinstance(parsed, Phone)
    return parsed


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=CLINIC_TZ)


async def jan(session: AsyncSession) -> VerifiedPatient:
    found = await patients.verify(session, phone("0470 11 22 33"), "Pieters", date(1985, 3, 12))
    assert found is not None
    return found


async def tom(session: AsyncSession) -> VerifiedPatient:
    found = await patients.verify(session, phone("0490 98 76 54"), "Walker", date(1988, 1, 20))
    assert found is not None
    return found


# --- verification -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("number", "name", "born", "ok"),
    [
        ("0470 11 22 33", "Pieters", date(1985, 3, 12), True),
        ("+32470112233", "peters", date(1985, 3, 12), True),  # small spelling error
        ("0470 11 22 33", "Pieters", date(1985, 3, 13), False),  # wrong date of birth
        ("0470 11 22 34", "Pieters", date(1985, 3, 12), False),  # wrong phone
        ("0470 11 22 33", "Claes", date(1985, 3, 12), False),  # someone else's name
    ],
)
async def test_verify(
    session_factory: Factory, number: str, name: str, born: date, ok: bool
) -> None:
    async with session_factory() as session:
        assert (await patients.verify(session, phone(number), name, born) is not None) is ok


async def test_register_new_patient_and_do_not_duplicate(session_factory: Factory) -> None:
    details = {
        "first_name": "Lotte",
        "last_name": "Smet",
        "phone": phone("0477 12 34 56"),
        "date_of_birth": date(1990, 4, 1),
        "language": "nl",
    }
    async with session_factory.begin() as session:
        first = await patients.register(session, **details)  # type: ignore[arg-type]
        again = await patients.register(session, **details)  # type: ignore[arg-type]
        count = await session.scalar(select(func.count()).select_from(Patient))
    assert first == again
    assert count == 6


# --- finding slots ------------------------------------------------------------------------


async def test_find_slots_respects_lead_time_and_spreads_choices(
    session_factory: Factory, now: datetime
) -> None:
    async with session_factory() as session:
        slots = await booking.find_slots(session, now, "checkup")
    assert [s.starts_at for s in slots] == [at(7, 11, 0), at(7, 13, 30), at(8, 8, 30)]


async def test_urgent_slots_start_now(session_factory: Factory, now: datetime) -> None:
    async with session_factory() as session:
        slots = await booking.find_slots(session, now, "emergency")
    assert slots[0].starts_at == at(7, 9, 0)


async def test_unknown_type(session_factory: Factory, now: datetime) -> None:
    async with session_factory() as session:
        with pytest.raises(BookingError, match=Problem.UNKNOWN_TYPE):
            await booking.find_slots(session, now, "implant")


async def test_a_taken_time_goes_to_another_dentist(
    session_factory: Factory, now: datetime
) -> None:
    async with session_factory.begin() as session:
        slot = (await booking.find_slots(session, now, "checkup", limit=1))[0]
        await booking.book(session, now, await jan(session), slot)
        again = (await booking.find_slots(session, now, "checkup", limit=1))[0]
    assert again.starts_at == slot.starts_at
    assert again.dentist_id != slot.dentist_id


# --- booking --------------------------------------------------------------------------------


async def test_book_and_check(session_factory: Factory, now: datetime) -> None:
    async with session_factory.begin() as session:
        patient = await jan(session)
        slot = (await booking.find_slots(session, now, "cleaning", limit=1))[0]
        booked = await booking.book(session, now, patient, slot, reason="tartar")
        upcoming = await booking.upcoming(session, now, patient)
    assert booked in upcoming
    assert booked.type_name("nl") == "tandreiniging"


async def test_two_callers_cannot_take_the_same_slot(
    session_factory: Factory, now: datetime
) -> None:
    async with session_factory.begin() as session:
        slot = (await booking.find_slots(session, now, "checkup", limit=1))[0]
        await booking.book(session, now, await jan(session), slot)
        with pytest.raises(BookingError, match=Problem.SLOT_TAKEN):
            await booking.book(session, now, await tom(session), slot)
        # The transaction is still usable after the lost race.
        assert len(await booking.upcoming(session, now, await tom(session))) == 2


async def test_patient_cannot_be_in_two_places(session_factory: Factory, now: datetime) -> None:
    async with session_factory.begin() as session:
        patient = await jan(session)
        first, second = (await booking.find_slots(session, now, "checkup", limit=1))[0], None
        await booking.book(session, now, patient, first)
        second = Slot(first.dentist_id + 1, "other", "checkup", first.starts_at, first.ends_at)
        with pytest.raises(BookingError, match=Problem.PATIENT_BUSY):
            await booking.book(session, now, patient, second)


@pytest.mark.parametrize(
    ("start", "problem"),
    [
        (at(13, 10, 0), "closed"),  # Sunday
        (at(25, 10, 0), "closed"),  # Christmas
        (at(7, 10, 0), "too_soon"),
        (at(7, 8, 0), "in_past"),
    ],
)
async def test_book_checks_the_rules_again(
    session_factory: Factory, now: datetime, start: datetime, problem: str
) -> None:
    async with session_factory.begin() as session:
        dentist = (await booking.find_slots(session, now, "checkup", limit=1))[0].dentist_id
        slot = Slot(dentist, "x", "checkup", start, start + timedelta(minutes=30))
        with pytest.raises(BookingError, match=problem):
            await booking.book(session, now, await jan(session), slot)


# --- rescheduling and cancelling ------------------------------------------------------------


async def test_reschedule_keeps_history(session_factory: Factory, now: datetime) -> None:
    async with session_factory.begin() as session:
        patient = await jan(session)
        old = (await booking.upcoming(session, now, patient))[0]
        # 15 minutes later with the same dentist overlaps the old time: allowed, as it is freed.
        new_start = old.starts_at + timedelta(minutes=15)
        old_row = await session.get(Appointment, old.id)
        assert old_row is not None
        slot = Slot(
            old_row.dentist_id, "x", "checkup", new_start, new_start + timedelta(minutes=30)
        )
        new = await booking.reschedule(session, now, patient, old.id, slot)
        await session.refresh(old_row)
    assert old_row.status == "rescheduled"
    assert old_row.replaced_by_id == new.id
    assert new.starts_at == new_start


async def test_cannot_change_someone_elses_appointment(
    session_factory: Factory, now: datetime
) -> None:
    async with session_factory.begin() as session:
        toms = (await booking.upcoming(session, now, await tom(session)))[0]
        with pytest.raises(BookingError, match=Problem.NOT_FOUND):
            await booking.cancel(session, now, await jan(session), toms.id, notice_hours=24)


async def test_cancel_twice_is_refused(session_factory: Factory, now: datetime) -> None:
    async with session_factory.begin() as session:
        patient = await jan(session)
        appointment = (await booking.upcoming(session, now, patient))[0]
        await booking.cancel(session, now, patient, appointment.id, notice_hours=24)
        with pytest.raises(BookingError, match=Problem.NOT_CHANGEABLE):
            await booking.cancel(session, now, patient, appointment.id, notice_hours=24)


async def test_late_cancellation_is_flagged(session_factory: Factory) -> None:
    tuesday_morning = at(8, 10, 0)  # Tom's filling is Tuesday 16:00: 6 hours away
    async with session_factory.begin() as session:
        patient = await tom(session)
        filling = (await booking.upcoming(session, tuesday_morning, patient))[0]
        result = await booking.cancel(
            session, tuesday_morning, patient, filling.id, notice_hours=24
        )
    assert filling.type_code == "filling"
    assert result.late


# --- clinic information and the conversation log ------------------------------------------


async def test_hours_come_from_the_database(
    session_factory: Factory, knowledge_file: object, now: datetime
) -> None:
    knowledge = load_knowledge(knowledge_file)  # type: ignore[arg-type]
    async with session_factory() as session:
        info = await clinic_info.clinic_info(session, knowledge, "hours", "nl", now.date())
    assert info["opening_hours"]["woensdag"] == "08:30-12:30"
    assert info["opening_hours"]["zondag"] == "gesloten"
    assert info["closed_on"] == ["25 december 2026 - 26 december 2026", "1 januari 2027"]


async def test_conversations_are_purged_with_their_turns(
    session_factory: Factory, now: datetime
) -> None:
    async with session_factory.begin() as session:
        old = await conversations.start(
            session, channel="text", language="en", now=now - timedelta(days=31), retention_days=30
        )
        await conversations.start(
            session, channel="text", language="en", now=now, retention_days=30
        )
        await conversations.add_turn(
            session,
            old,
            seq=1,
            role="tool",
            text="",
            stage="identify",
            tool_name="lookup_patient",
            tool_args={"phone": "0470112233", "last_name": "Pieters"},
        )
        turn = await session.scalar(select(ConversationTurn))
        assert turn is not None
        assert turn.tool_args == {"phone": "047*****33", "last_name": "P."}

        assert await conversations.purge_expired(session, now) == 1
        assert await session.scalar(select(func.count()).select_from(Conversation)) == 1
        assert await session.scalar(select(func.count()).select_from(ConversationTurn)) == 0
