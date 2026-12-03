"""Finding, verifying and registering patients."""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from receptionist.db.models import Patient
from receptionist.domain.names import names_match
from receptionist.domain.phone import Phone
from receptionist.knowledge import Lang


@dataclass(frozen=True)
class VerifiedPatient:
    """A caller whose identity was checked. Booking changes require one.

    Only verify() and register() create these; the agent never builds one from LLM input.
    """

    id: int
    first_name: str
    last_name: str
    phone_e164: str


async def verify(
    session: AsyncSession, phone: Phone, last_name: str, date_of_birth: date
) -> VerifiedPatient | None:
    """Phone and date of birth must match exactly, the last name loosely (speech errors)."""
    candidates = await session.scalars(
        select(Patient).where(
            Patient.phone_e164 == phone.e164, Patient.date_of_birth == date_of_birth
        )
    )
    for patient in candidates:
        if names_match(last_name, patient.last_name):
            return _verified(patient)
    return None


async def register(
    session: AsyncSession,
    *,
    first_name: str,
    last_name: str,
    phone: Phone,
    date_of_birth: date,
    language: Lang,
) -> VerifiedPatient:
    """Create a patient, or return the existing one if these details are already known."""
    existing = await verify(session, phone, last_name, date_of_birth)
    if existing:
        return existing
    patient = Patient(
        first_name=first_name,
        last_name=last_name,
        phone_e164=phone.e164,
        date_of_birth=date_of_birth,
        language=language,
    )
    session.add(patient)
    await session.flush()
    return _verified(patient)


def _verified(patient: Patient) -> VerifiedPatient:
    return VerifiedPatient(
        id=patient.id,
        first_name=patient.first_name,
        last_name=patient.last_name,
        phone_e164=patient.phone_e164,
    )
