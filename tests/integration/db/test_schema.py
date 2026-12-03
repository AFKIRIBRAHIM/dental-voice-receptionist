from datetime import datetime, timedelta

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from receptionist.db.models import Appointment, Base, Patient
from receptionist.db.seed import APPOINTMENTS, PATIENTS


def _diff(conn: Connection) -> list[object]:
    return list(compare_metadata(MigrationContext.configure(conn), Base.metadata))


async def test_migrations_match_the_models(connection: AsyncConnection) -> None:
    assert await connection.run_sync(_diff) == []


@pytest.mark.usefixtures("seeded")
async def test_seed_creates_patients_and_appointments(
    session_factory: async_sessionmaker[AsyncSession], now: datetime
) -> None:
    async with session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(Patient)) == len(PATIENTS)
        appointments = (await session.scalars(select(Appointment))).all()
    assert len(appointments) == len(APPOINTMENTS)
    assert all(a.starts_at > now for a in appointments)


async def _overlapping(session: AsyncSession, status: str = "booked") -> Appointment:
    existing = (await session.scalars(select(Appointment).limit(1))).one()
    return Appointment(
        patient_id=existing.patient_id,
        dentist_id=existing.dentist_id,
        type_code="checkup",
        starts_at=existing.starts_at + timedelta(minutes=15),
        ends_at=existing.ends_at + timedelta(minutes=15),
        status=status,
    )


@pytest.mark.usefixtures("seeded")
async def test_database_rejects_double_booking(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        session.add(await _overlapping(session))
        with pytest.raises(IntegrityError, match="ex_appointments_no_overlap"):
            await session.flush()


@pytest.mark.usefixtures("seeded")
async def test_cancelled_appointment_does_not_block_the_slot(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        session.add(await _overlapping(session, status="cancelled"))
        await session.flush()
